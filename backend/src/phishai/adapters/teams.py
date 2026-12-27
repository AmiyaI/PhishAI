"""Teams in the single table (docs/architecture.md, Team mode, Data model).

Like the rest of the adapter it only gets, puts and updates items: nothing is queried and
nothing is deleted by a request. What a person's leaving or a team's deletion erases is an
update that removes the contents and lets the emptied item expire at once.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from botocore.exceptions import BotoCoreError, ClientError

from phishai.adapters.dynamodb import (
    _CONDITION_FAILED,
    _CONTENTION,
    LOG_PAGE,
    TEAM_PROGRESS_ATTRIBUTE,
    TEAM_SK,
    TTL_ATTRIBUTE,
    DynamoTable,
    Item,
    _cancellation_reasons,
    _key,
    _serialize,
    team_activity_sort_key,
    team_member_sort_key,
    team_pk,
    team_pointer_pk,
)
from phishai.domain.persisted import read_json, storage_json
from phishai.domain.teams.model import (
    MemberProgress,
    TeamActivityEntry,
    TeamMember,
    TeamState,
)
from phishai.ports import TeamConflictError, TeamPointer, TeamWrite

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef

TEAM_ATTRIBUTE = "team"
POINTER_TEAM = "teamId"
POINTER_MEMBER = "memberId"
LOG_ENTRIES = "entries"
LOG_FIRST = "firstEntry"


def _epoch(instant: datetime) -> str:
    return str(int(instant.timestamp()))


def _condition_failed(error: ClientError) -> bool:
    """Whether the one write of a transaction was refused by its own condition."""
    reasons = error.response.get("CancellationReasons", [])
    return [r.get("Code") for r in reasons] == [_CONDITION_FAILED]


class DynamoTeamStore(DynamoTable):
    # Reads

    def get_team_pointer(self, user_id: str) -> TeamPointer | None:
        values = self._get(team_pointer_pk(user_id), TEAM_SK) or {}
        if POINTER_MEMBER not in values:  # none, or erased and waiting to expire
            return None
        return TeamPointer(team_id=values[POINTER_TEAM], member_id=values[POINTER_MEMBER])

    def get_team(self, team_id: str) -> TeamState | None:
        values = self._get(team_pk(team_id), TEAM_SK) or {}
        return read_json(TeamState, values[TEAM_ATTRIBUTE]) if TEAM_ATTRIBUTE in values else None

    def get_member_progress(self, team_id: str, member_id: str) -> MemberProgress | None:
        values = self._get(team_pk(team_id), team_member_sort_key(member_id))
        if values is None:
            return MemberProgress()
        if TEAM_PROGRESS_ATTRIBUTE not in values:
            return None
        return read_json(MemberProgress, values[TEAM_PROGRESS_ATTRIBUTE])

    def get_team_activity(
        self, team_id: str, start: int, stop: int
    ) -> tuple[TeamActivityEntry, ...]:
        found: list[TeamActivityEntry] = []
        for page in range(start // LOG_PAGE, -(-stop // LOG_PAGE)):
            values = self._get(team_pk(team_id), team_activity_sort_key(page)) or {}
            if LOG_ENTRIES not in values:  # expired
                continue
            found += [
                read_json(TeamActivityEntry, text)
                for n, text in enumerate(values[LOG_ENTRIES], int(values[LOG_FIRST]))
                if start <= n < stop
            ]
        return tuple(found)

    # Writes

    def save_team(self, write: TeamWrite) -> None:
        state = write.state
        items = [
            self._versioned(
                _key(team_pk(state.id), TEAM_SK),
                {TEAM_ATTRIBUTE: storage_json(state)},
                state.version,
                write.expected_version,
            ),
            self._logged(write),
        ]
        if write.joined is not None:
            items.append(self._pointed(state, write.joined, write.replaces))
        if write.gone is not None:
            items += self._gone(state.id, write.gone.user_id, write.gone.id, write.entry.at)
        self._transact(items)

    def close_team(self, state: TeamState, now: datetime) -> None:
        self._transact(
            [
                self._erased(
                    team_pk(state.id),
                    TEAM_SK,
                    now,
                    remove=(TEAM_ATTRIBUTE,),
                    condition="#version = :expected",
                    values={":expected": {"N": str(state.version)}},
                )
            ]
        )

    def erase_team(self, state: TeamState, now: datetime) -> int:
        # The team's record is gone, so nothing below is reached by any read: each item is
        # erased on its own. One that fails expires on its own date; a pointer has none, and
        # is erased when the person next looks at their team (erase_membership).
        writes = [w for m in state.members for w in self._gone(state.id, m.user_id, m.id, now)]
        for page in range(-(-state.activity_count // LOG_PAGE)):
            key = team_activity_sort_key(page)
            log = (LOG_ENTRIES, LOG_FIRST)
            writes.append(self._erased(team_pk(state.id), key, now, remove=log))
        return self._erase_each(writes)

    def erase_membership(self, user_id: str, pointer: TeamPointer, now: datetime) -> int:
        return self._erase_each(self._gone(pointer.team_id, user_id, pointer.member_id, now))

    def _erase_each(self, writes: list[TransactWriteItemTypeDef]) -> int:
        """Each write on its own; returns how many failed. A pointer that is no longer this
        membership's is no failure: another request erased it, or the person has joined a
        team since."""
        failed = 0
        for write in writes:
            try:
                self._client.transact_write_items(TransactItems=[write])
            except ClientError as error:
                failed += not _condition_failed(error)
            except BotoCoreError:
                failed += 1
        return failed

    def _transact(self, items: list[TransactWriteItemTypeDef]) -> None:
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is not None and (
                _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons)
            ):
                raise TeamConflictError from error
            raise

    def _logged(self, write: TeamWrite) -> TransactWriteItemTypeDef:
        """The change's entry, appended to the page its number falls in. The team's version,
        in the same transaction, keeps the entries in order and written once; the page's
        own condition only holds it to the entries that can be before this one.

        A page nothing was added to for as long as pages are kept has expired, with room
        left in it. The next entry starts it again, and `firstEntry` says which entry of
        the log the page now begins with."""
        number = write.state.activity_count - 1
        page, before = divmod(number, LOG_PAGE)
        values: Item = {
            ":new": {"L": [{"S": storage_json(write.entry)}]},
            ":empty": {"L": []},
            ":number": {"N": str(number)},
            ":ttl": {"N": _epoch(write.entry_expires_at)},
        }
        condition = "attribute_not_exists(#entries)"
        if before:
            condition += " OR size(#entries) <= :before"
            values[":before"] = {"N": str(before)}
        return {
            "Update": {
                "TableName": self._table,
                "Key": _key(team_pk(write.state.id), team_activity_sort_key(page)),
                "UpdateExpression": "SET #entries = list_append("
                "if_not_exists(#entries, :empty), :new),"
                " #first = if_not_exists(#first, :number), #ttl = :ttl",
                "ConditionExpression": condition,
                "ExpressionAttributeNames": {
                    "#entries": LOG_ENTRIES,
                    "#first": LOG_FIRST,
                    "#ttl": TTL_ATTRIBUTE,
                },
                "ExpressionAttributeValues": values,
            }
        }

    def _pointed(
        self, state: TeamState, member: TeamMember, replaces: TeamPointer | None
    ) -> TransactWriteItemTypeDef:
        """The account's pointer to this team, unless another request gave it one first:
        what keeps a person in at most one team."""
        fields = {
            POINTER_TEAM: state.id,
            POINTER_MEMBER: member.id,
        }
        names = {f"#p{n}": name for n, name in enumerate(fields)}
        values = _serialize({f":p{n}": value for n, value in enumerate(fields.values())})
        condition = "attribute_not_exists(#p1)"
        if replaces is not None:
            condition = "#p1 = :stale"
            values[":stale"] = {"S": replaces.member_id}
        return {
            "Update": {
                "TableName": self._table,
                "Key": _key(team_pointer_pk(member.user_id), TEAM_SK),
                "UpdateExpression": "SET "
                + ", ".join(f"{n} = :{n[1:]}" for n in names)
                + " REMOVE #ttl",
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names | {"#ttl": TTL_ATTRIBUTE},
                "ExpressionAttributeValues": values,
            }
        }

    def _gone(
        self, team_id: str, user_id: str, member_id: str, now: datetime
    ) -> list[TransactWriteItemTypeDef]:
        """A member's pointer and their part of the record, erased. The pointer only while
        it is still this membership's."""
        pointer = self._erased(
            team_pointer_pk(user_id),
            TEAM_SK,
            now,
            remove=(POINTER_TEAM, POINTER_MEMBER),
            condition="#r1 = :member",
            values={":member": {"S": member_id}},
        )
        part = self._erased(
            team_pk(team_id),
            team_member_sort_key(member_id),
            now,
            remove=(TEAM_PROGRESS_ATTRIBUTE,),
        )
        return [pointer, part]

    def _erased(
        self,
        pk: str,
        sk: str,
        now: datetime,
        *,
        remove: tuple[str, ...],
        condition: str | None = None,
        values: Mapping[str, Any] | None = None,
    ) -> TransactWriteItemTypeDef:
        """An item emptied and due to expire now. Its version moves on, so a write planned
        from what it held fails instead of filling it again."""
        names = {f"#r{n}": name for n, name in enumerate(remove)}
        update: TransactWriteItemTypeDef = {
            "Update": {
                "TableName": self._table,
                "Key": _key(pk, sk),
                "UpdateExpression": "ADD #version :one SET #ttl = :now REMOVE " + ", ".join(names),
                "ExpressionAttributeNames": names | {"#version": "version", "#ttl": TTL_ATTRIBUTE},
                "ExpressionAttributeValues": {
                    ":one": {"N": "1"},
                    ":now": {"N": _epoch(now)},
                    **(values or {}),
                },
            }
        }
        if condition is not None:
            update["Update"]["ConditionExpression"] = condition
        return update
