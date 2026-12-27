/**
 * Generated from api/openapi.yaml by `pnpm generate:api`.
 * Do not edit by hand: change the contract, then regenerate.
 */

export interface paths {
    "/v1/demo/scenarios": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Curated scenarios for the public demo. No model call is made. */
        get: operations["listDemoScenarios"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/demo/scenarios/{scenarioId}/attempts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Grade a demo answer. Stateless and never calls a model. */
        post: operations["submitDemoAttempt"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/waitlist": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Join the waitlist while account sign up is closed, or ask to hear about one offer. Public, and never calls a model.
         * @description Open only while the environment's sign up mode is `waitlist` (account sign up is then closed at the user pool, and existing accounts still sign in). In `open` mode the answer is 409 `signup_open`: create an account instead.
         *
         *     A request that names an `interest` (1.12.0) is for that interest's own list instead, which is open in both modes: the visitor asks to be written to about that offer, not when accounts open. Each list is separate: its own entries, its own count of admitted joins under the same maximum, and its own consent text (`consentVersion` must be a text shown for the list named, or 400). Everything below holds for each list alike, and the daily limits count requests to any of them together.
         *
         *     No answer, and no sequence of answers, says whether an address is on the list: joining again gets the same 202 and changes nothing the entry records (it keeps the first join's day, consent version and source, and its expiry). The address is stored with the UTC day of its first join, the consent version, the optional coarse source and a random revision, and nothing else; an entry stops being used 365 days after the day of its first join, a repeat does not extend that, and it is then deleted automatically, usually within a few days. Requests are counted per network (an IPv4 address or an IPv6 /48) and across everyone per UTC day (quota kind `waitlist`; 429 `quota_exceeded` with `Retry-After`), and the list admits a fixed number of joins, repeats included: once it is full, every request the daily limits let through (they are checked first) is 409 `waitlist_full`. The 202 is a receipt, the same for every accepted request: it never says the address is on the list. A request whose hidden field is filled is answered exactly like any other and stores no address. The refusals (400, 409, 429 with their codes) come before anything is stored for the request. Any other answer, or none (the network, a timeout, a gateway's own 5xx), says nothing definite: the join may have been stored, and sending the same request again is safe (one entry per address).
         */
        post: operations["joinWaitlist"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scenarios": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Generate a scenario targeted at the learner's weakest indicators.
         * @deprecated
         * @description Deprecated: practice moves to rounds (startRound), served from the shared practice pool, which costs no model call per item. Kept until the site has moved, then removed one release later.
         */
        post: operations["generateScenario"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scenarios/{scenarioId}/attempts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Grade an answer, record it, and return coaching. */
        post: operations["submitAttempt"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scenarios/{scenarioId}/audio": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Synthesize (once) and return a short lived URL for the audio of a voice scenario. Counts against the daily quota only when synthesis runs. */
        post: operations["createScenarioAudio"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/progress": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The learner's totals, accuracy by channel and weakest indicators.
         * @deprecated
         * @description Deprecated: replaced by getProgression (GET /v1/me/progression), the XP, level, daily streak and accuracy of rounds. Its `currentStreak` is a run of correct answers on the older per learner flow. Kept until the site has moved, then removed one release later.
         */
        get: operations["getProgress"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/analyses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Assess a pasted message or URL for phishing indicators. */
        post: operations["analyzeMessage"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/rounds": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start a practice round of up to 8 items from the shared scenario pool. Never calls a model and counts against no quota.
         * @description Items are ones the learner has never been served, by scenario or by template (a round of spaced revisits is the exception). Each place's channel is chosen first, among channels holding both kinds for the learner, and given one item of each kind in advance, ordered by nearness to the learner's difficulty across the channel's places (the first half aimed at the learner's weakest red flags); then its kind, by a fair coin of its own, picks one of the two. So a place can serve an item farther from the learner's difficulty while a nearer one of its kind goes unused, and nothing shown before an answer (channel, place, how many items, earlier grades and what they told) tells it; an item's difficulty is told only with its answer. Starting a round closes the learner's open round first, which is recorded (abandoned unless every item was answered before it expired) and returned as `closedRound`. Safe to retry: the client chooses `roundId`, and a request that repeats an id the learner already used returns that round with 200 instead of starting another. When the pool cannot give the learner a round that counts, the answer is 409 `pool_exhausted` with the number of new scenarios needed before a round can start (addPracticePoolItem), or 409 `out_of_practice` when the learner has met every scenario that can be made for now; a smaller round is served, never a padded one. A round never serves the items held for the learner's fix-it checks (getFixIts), so practising a lot in one day cannot use them up. A client that shows the correction phase sends `corrections: true`, and the round then cannot be completed, by a client that says it shows the phase, until every item answered wrongly in it has been answered right again (answerRoundItemCorrection). `fixItCheck: true` opens a fix-it check instead (Round `kind` `fix_it_check`): two new items of the fix-it's module, one similar to the mistake and one of the other kind, in random order, of the fix-it named by `fixItId` or else the oldest that is ready. Only the first of the two answered counts in the module's record; the fix-it closes when both are answered right. A check is a round in every other way (it replaces an open round, expires, closes and is replayed the same way); it earns no round bonus or streak day. When no check can start (no open fix-it, or not the one named, is `ready`), the answer is 409 `conflict` and nothing is changed.
         */
        post: operations["startRound"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/rounds/current": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The learner's open round, with the results of the items answered so far.
         * @description A round that has expired is settled when it is next read or changed, by this or any other progression request: closed as it stood at its expiry, its unanswered items counted as misses. Once settled it is no longer open (404); completeRound still returns its summary.
         */
        get: operations["getCurrentRound"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/rounds/{roundId}/items/{itemId}/answer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Record and grade the learner's verdict on one round item.
         * @description The server grades the verdict, measures the answer time and pays the item's XP in the same write. Only the first verdict for an item is recorded; a repeat, also after the round closed, returns that first result (its `verdict` shows what was recorded) and pays nothing more. The first answer is the one that is scored: a new item's answer enters its module's record (`module`), and a wrong one opens a fix-it.
         */
        post: operations["answerRoundItem"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/rounds/{roundId}/items/{itemId}/correction": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Answer again an item of the round that was answered wrongly (the correction phase).
         * @description Only for a round started with `corrections: true`, once every item has its first answer, and only for an item whose first answer was wrong. The learner has already been shown why, so a correction earns nothing and counts nowhere: not in a module's record, accuracy, the skill estimate or achievements. A wrong correction shows the explanation again and the item stays pending; a right one clears it. `attempt` numbers the tries at this item from 1 (the item's `correction.attempts` + 1), so a retry (a recorded attempt with the verdict recorded for it) returns what was recorded instead of grading again; a recorded attempt with the other verdict (another device answered it first) or a skipped number is 409 `attempt_out_of_step`. Once the item is corrected, a later attempt returns the right one. Answers after the round expired are refused (409).
         */
        post: operations["answerRoundItemCorrection"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/rounds/{roundId}/completion": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Close a round and return what it earned.
         * @description Closes the round now; items still unanswered count as misses and make it abandoned. A round whose items were all answered before it expired counts as finished when its last item was answered, whenever this request arrives. Safe to retry: a closed round returns the summary recorded when it closed, including a round that expired and was settled when it was next read. A client that shows the correction phase sends `corrections: true`; for such a client a round started with `corrections: true` is finished only once every item answered wrongly in it has been answered right again, before it expires: while it is open, not expired and such an item is left, the answer is 409 `corrections_pending` and nothing changes. A client that sends no body (every client before 1.7.0) completes such a round as a round without the phase: it counts as finished when every item has its first answer, and the corrections left are not asked for. So a client that does not know the phase can always finish a round another device started with it.
         */
        post: operations["completeRound"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/practice-pool/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Generate one scenario into the shared practice pool, chosen for what this learner's next round lacks. One model call, counted against the `pool` quota.
         * @description A fallback for a learner who is ahead of the pool: the pool is seeded with every template of the scenario library, and a scheduled filler publishes templates added later. Refused, before anything is counted, when the pool already holds a full round at the learner's level (409 `conflict`), when the learner has met every scenario that can be made (409 `out_of_practice`) or while another request is generating what they need (503, retry after Retry-After). The response says how many more are needed before a round can start; it never says what was generated.
         */
        post: operations["addPracticePoolItem"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/practice-pool/items/{itemId}/audio": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Synthesize (once per item, for every learner) and return a short lived URL for the audio of a voice item the learner was served in a round or review.
         * @description The clip is shared and kept as long as the item: the seed and the scheduled filler render every pooled voice item's clip under the pool's own budget. A learner served an item before that renders it once, for everyone, counting one unit of their `audio` quota; every later request, by any learner who was served the item, gets the cached clip and counts nothing. Not found for an item this learner was never served.
         */
        post: operations["createPoolItemAudio"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/progression": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** XP, level, streak, achievements, accuracy, how the learner's verdicts lean, and the score of each module. */
        get: operations["getProgression"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Round items the learner answered wrongly and has not yet reviewed correctly, newest first. */
        get: operations["listReviewItems"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/reviews/{itemId}/answer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Grade a review of a past miss. A correct review earns XP for the first 3 a day.
         * @description A correct review is recorded once; a repeat returns it and pays nothing more. A wrong review leaves the item to review again. Each review of an item names its `attempt` (1, 2, ...; listReviewItems says how many are recorded), as corrections do: a retry (a recorded attempt with the verdict recorded for it) returns what was recorded and changes nothing, so a lost response can be retried safely. An attempt that names a recorded attempt with the other verdict (another device answered it first) or skips a number is refused (409 `attempt_out_of_step`, with `attempts`), so a second device's answer is never answered as a retry. The next number is always accepted. Each numbered attempt is logged exactly once up to the logging bound, the first 20 wrong attempts at the item; past it a wrong attempt is counted (in `attempts`) but not logged, and a right attempt is always logged, once. A request without `attempt` (a client before 1.7.0) makes the next attempt; it cannot be told from its own retry, so a wrong one is logged at most once per item per learner day, and never past the bound (a retry on a later day is logged as another attempt). A review never closes a fix-it: its answer was shown.
         */
        post: operations["answerReviewItem"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/fix-its": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The learner's open fix-its, the ones that need the learner first.
         * @description A fix-it is opened by a wrong or missing first answer to a new item in a round (and by each miss that was waiting for review when modules were introduced). It closes when the learner has seen why (acknowledgeFixIt, or a right correction in the round) and then, from a later day and at least 8 hours after the mistake, passes its fix-it check (startRound with `fixItCheck`): two new items of its module, one similar to the mistake and one of the other kind, both answered right. Rounds never serve the items held for checks. Each fix-it shows the item it was opened for with its answer and red flags, since the learner has already been graded on it; a check holds one item of each kind in random order, so the fix-it's kind says nothing about which of its items is which.
         */
        get: operations["getFixIts"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/fix-its/{itemId}/acknowledgement": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Record that the learner has seen why they were wrong (a fix-it's first step).
         * @description Recorded once; a repeat returns the fix-it as recorded. Not found when no fix-it of that item is open.
         */
        post: operations["acknowledgeFixIt"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me/records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The learner's own records, for download.
         * @description Every answer the learner gave in rounds and reviews (append-only, in order), every module event (status changes and fix-its, each with the pass mark and rules version it was decided under) and each module's score, with the fields an LMS reads (SCORM 2004, xAPI, cmi5, LTI AGS; docs/progression.md). Ids only: no scenario text. Recognition scores on PhishAI's practice items, not a measure of how anyone handles real messages. Paged: each response holds the modules and at most 200 entries of each log, from `cursor` (none: the start); `nextCursor` names the next page until both logs are read (RecordsCursor says what a cursor is). A page stays well under 200 KB however long the learner's history.
         */
        get: operations["getLearnerRecords"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The caller's own team, or none.
         * @description Every team operation carries `x-feature: team`: it exists only in an environment where the owner turned team mode on. Elsewhere the routes do not exist and nothing else changes (docs/architecture.md, Team mode).
         *
         *     A person is in at most one team, and every team operation acts on the caller's own: no request names a team, so none can reach another one. What anyone may do is decided by their role on the server, on every request. A person without a team, a member who may not do what was asked and a member id, invitation or assignment of another team all get the same 404 `not_found`.
         */
        get: operations["getTeam"];
        put?: never;
        /**
         * Create a team and become its owner.
         * @description The caller takes the first seat and appears in the team's reports like anyone else. Names are not unique, so a name says nothing about other teams. 409 `already_in_team`: leave or delete the current team first.
         */
        post: operations["createTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/invitation-preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * What an invitation link leads to, before joining. Changes nothing.
         * @description The token travels in the body, never in an address, so no access log holds it. A link that expired, was withdrawn, was used up, or never existed gets the same 404 `invitation_not_valid`.
         */
        post: operations["previewTeamInvitation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/join": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Join the team an invitation link leads to.
         * @description `disclosureVersion` names the text the person was shown about what the team's managers will and will not see. Nothing from before the join is ever shared with the team. A repeat by someone already in that team changes nothing and uses the link up no further (200). 404 `invitation_not_valid` as for previewTeamInvitation; 409 `already_in_team` (another team) or `team_full` (every seat is taken; the link is not used up).
         */
        post: operations["joinTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/leave": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Leave the team. The caller is out of its reports at once.
         * @description The team's record of the caller (rounds, training, name) is removed in the same write. 409 `conflict` for the owner, who transfers the ownership or deletes the team instead.
         */
        post: operations["leaveTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/display-name": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Change the name the caller's team shows for them.
         * @description At most 3 changes a day, in the team's time zone; 409 `conflict` after that. Each one is an entry in the log the managers read, which one person must not be able to fill.
         */
        post: operations["setTeamDisplayName"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/name": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Rename the team. Owner only. */
        post: operations["renameTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/report": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Who did what training. Owner and managers.
         * @description Everything a manager can see about a person is in `TeamMemberRecord`, and nothing about their answers is. Accuracy exists only for the team as a whole, for months that are over, and only with at least `minimumPeople` people in it. It is of one moment: 503 when people kept leaving while it was read.
         */
        get: operations["getTeamReport"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/invitations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * The live invitation links and the seats. Owner and managers.
         * @description A link's token is shown once, when it is created, and never again.
         */
        get: operations["listTeamInvitations"];
        put?: never;
        /**
         * Create an invitation link to copy and send. Owner and managers.
         * @description PhishAI sends nothing to anyone. The answer holds the only copy of the token there will ever be: the server keeps its hash. 409 `conflict` when the team already has the most links it may have at once.
         */
        post: operations["createTeamInvitation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/invitations/{invitationId}/revocation": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Withdraw an invitation link at once. Owner and managers. */
        post: operations["revokeTeamInvitation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/assignments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Ask everyone in the team to finish a number of rounds by a date. Owner and managers.
         * @description Rounds finished from the day it is created count, up to and including the due date, in the team's time zone. A repeating assignment starts a new period the day after each due date, and each period stands on its own. 409 `conflict` when 10 assignments are running already: one of them has to end first. Finished ones never stand in the way. A team keeps 120 with them, and past that the finished one that was due longest ago leaves the report for the new one.
         */
        post: operations["createTeamAssignment"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/assignments/{assignmentId}/end": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Stop an assignment. Owner and managers.
         * @description A period still running is withdrawn and no new one starts. Periods whose due date has passed stay in the report. Ending one that is still in the report again changes nothing.
         */
        post: operations["endTeamAssignment"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/members/{memberId}/removal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Remove a person from the team. They are out of its reports at once.
         * @description A manager removes members; the owner also removes managers. The owner cannot be removed, and nobody removes themselves here (leaveTeam). Anyone else's id is 404.
         */
        post: operations["removeTeamMember"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/members/{memberId}/role": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Make a member a manager, or a manager a member. Owner only. */
        post: operations["setTeamMemberRole"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/transfer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Hand the team to one of its managers. Owner only.
         * @description The manager becomes the owner and the caller a manager, in one write: a team always has exactly one owner. 409 `conflict` when the person is not a manager yet.
         */
        post: operations["transferTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/deletion": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete the team and everything it recorded. Owner only.
         * @description `name` repeats the team's name, so a stale page or a slip deletes nothing (400 when it differs). Everyone is without a team at once; their own progress is theirs and is untouched.
         */
        post: operations["deleteTeam"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/team/activity": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * What was changed in the team, newest first. Owner and managers.
         * @description Changes to the team only, never anyone's practice. People are named as the team names them now; someone who has left is not named at all.
         */
        get: operations["getTeamActivity"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** @enum {string} */
        ScenarioType: "email" | "voice" | "web";
        /** @enum {string} */
        Verdict: "phishing" | "legitimate";
        /**
         * @description The taxonomy used for red flags, coaching and adaptive targeting. Request-based categories name what a message asks the learner to do (the ask), the strongest sign of phishing: credential_request, payment_or_gift_card_request, unexpected_attachment, code_request, money_transfer_request, remote_access_request, personal_information_request, callback_request and secrecy_request (the last six added in 1.5.0).
         *     This enum is open (x-open-enum): a minor version may add a value, and the API may return it before a client built from an older version of this file knows it. Clients must accept any value that matches the pattern, show an unknown one as a generic warning sign and count it with other unknown ones, and must not reject the response. The other open enums (1.7.0: RoundKind, ModuleStatus, CapReason, FixItCause, FixItState, AnswerPhase, ModuleEventKind; 1.8.0: ProblemCode and QuotaKind; 1.13.0: QuotaScope and TeamActivityKind) follow the same rule, each saying how to show an unknown value; every other enum is closed.
         * @enum {string}
         */
        IndicatorCategory: ("lookalike_domain" | "suspicious_link" | "urgency_or_threat" | "credential_request" | "payment_or_gift_card_request" | "sender_mismatch" | "impersonation" | "unexpected_attachment" | "too_good_to_be_true" | "poor_grammar_or_formatting" | "code_request" | "money_transfer_request" | "remote_access_request" | "personal_information_request" | "callback_request" | "secrecy_request") | (string & Record<never, never>);
        Difficulty: number;
        ScenarioId: string;
        /** @description A scenario with the answer withheld. `type` selects the content shape. */
        Scenario: components["schemas"]["EmailScenario"] | components["schemas"]["VoiceScenario"] | components["schemas"]["WebScenario"];
        EmailScenario: {
            id: components["schemas"]["ScenarioId"];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "email";
            /** @description Optional from 1.9.0: a round's item not answered yet will come without it, so nothing shown before an answer says how hard the item is (its answer's `difficulty` says it after). Present everywhere else. */
            difficulty?: components["schemas"]["Difficulty"];
            organization: components["schemas"]["Organization"];
            content: components["schemas"]["EmailContent"];
        };
        VoiceScenario: {
            id: components["schemas"]["ScenarioId"];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "voice";
            /** @description Optional from 1.9.0: a round's item not answered yet will come without it, so nothing shown before an answer says how hard the item is (its answer's `difficulty` says it after). Present everywhere else. */
            difficulty?: components["schemas"]["Difficulty"];
            organization: components["schemas"]["Organization"];
            content: components["schemas"]["VoiceContent"];
        };
        WebScenario: {
            id: components["schemas"]["ScenarioId"];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "web";
            /** @description Optional from 1.9.0: a round's item not answered yet will come without it, so nothing shown before an answer says how hard the item is (its answer's `difficulty` says it after). Present everywhere else. */
            difficulty?: components["schemas"]["Difficulty"];
            organization: components["schemas"]["Organization"];
            content: components["schemas"]["WebContent"];
        };
        /** @description The real company the scenario is about: the one a phishing scenario impersonates, or the one a legitimate scenario comes from. Clients use it to show the company's logo and colour, so a scenario looks like that company's messages. It is derived from the company alone, never from the scenario, so every scenario about one company carries the same object whether it is phishing or legitimate, and it reveals nothing about the answer. PhishAI is not affiliated with these companies. */
        Organization: {
            /** @description Stable identifier of the company. */
            id: string;
            /** @description The name the company uses for itself. */
            name: string;
            /** @description Slug of the company's icon in Simple Icons (simpleicons.org), which clients bundle and draw themselves; nothing is fetched. Null when Simple Icons has no icon for the company: clients then show its name as a wordmark and never draw a substitute logo. */
            logo: string | null;
            /** @description The company's primary brand colour. Clients choose readable text and logo backgrounds for it; it is not guaranteed to contrast with any particular surface. */
            color: string;
        };
        /** @description Every string in scenario content is untrusted text. Clients render it as text, never as HTML, and never turn it into a navigable link. */
        EmailContent: {
            fromName: string;
            fromAddress: string;
            subject: string;
            body: string;
            linkText?: string;
            /** @description Displayed only. Hosts are limited to reserved example domains. */
            linkUrl?: string;
        };
        VoiceContent: {
            callerId: string;
            claimedIdentity: string;
            transcript: string;
            /** @description Present only for demo scenarios that ship with pre-rendered audio. */
            audioUrl?: string;
        };
        WebContent: {
            /** @description Displayed only. Hosts are limited to reserved example domains. */
            url: string;
            pageTitle: string;
            brandName: string;
            formFields: string[];
            submitLabel: string;
            notice?: string;
        };
        AttemptRequest: {
            verdict: components["schemas"]["Verdict"];
        };
        RedFlag: {
            category: components["schemas"]["IndicatorCategory"];
            /** @description The exact part of the scenario that shows it. */
            evidence: string;
        };
        AttemptResult: {
            /** @description The verdict that was recorded for this scenario. */
            verdict: components["schemas"]["Verdict"];
            correct: boolean;
            answer: components["schemas"]["Verdict"];
            redFlags: components["schemas"]["RedFlag"][];
            explanation: string;
        };
        Progress: {
            totalAttempts: number;
            correctAttempts: number;
            currentStreak: number;
            byType: {
                email: components["schemas"]["TypeStats"];
                voice: components["schemas"]["TypeStats"];
                web: components["schemas"]["TypeStats"];
            };
            /** @description Per indicator, `seen` counts attempted scenarios that contained it and `missed` counts those the learner answered incorrectly. Sorted by missed, highest first. */
            weakestIndicators: {
                category: components["schemas"]["IndicatorCategory"];
                missed: number;
                seen: number;
            }[];
            recent: {
                scenarioId: components["schemas"]["ScenarioId"];
                type: components["schemas"]["ScenarioType"];
                correct: boolean;
                /** Format: date-time */
                attemptedAt: string;
            }[];
        };
        TypeStats: {
            attempts: number;
            correct: number;
            difficulty: components["schemas"]["Difficulty"];
        };
        Analysis: {
            /** @enum {string} */
            verdict: "likely_phishing" | "suspicious" | "likely_legitimate";
            /** @enum {string} */
            confidence: "low" | "medium" | "high";
            summary: string;
            indicators: {
                category: components["schemas"]["IndicatorCategory"];
                evidence: string;
                /** @enum {string} */
                severity: "low" | "medium" | "high";
            }[];
            recommendedActions: string[];
            /** @description The XP this analysis earned (10 for the first 2 a day) and any achievements it completed. Absent when the award could not be recorded because storage stayed busy; the analysis itself is complete. */
            progression?: {
                xpAwarded: number;
                achievementsEarned: components["schemas"]["Achievement"][];
                /** @description The learner's level after this award. */
                level: components["schemas"]["LevelProgress"];
                levelsGained: components["schemas"]["LevelsGained"];
            };
        };
        /** @description Chosen by the client (a lowercase UUID), so a retried start returns the same round. */
        RoundId: string;
        /** @description An IANA time zone name, such as Europe/Paris. The streak, the first round bonus and the daily review and analysis limits follow the learner's local date in it. A different zone is accepted at most once in 24 hours; until then the stored one stays in effect. A well formed name the zone database does not know (Chromium reports Etc/Unknown when it cannot tell) does not block practice: the round starts and the stored zone is kept, which is UTC until a known zone is sent. */
        TimeZone: string;
        StartRoundRequest: {
            roundId: components["schemas"]["RoundId"];
            timeZone: components["schemas"]["TimeZone"];
            /**
             * @description True from a client that shows the correction phase: the round then cannot be completed until every item answered wrongly in it is answered right again (answerRoundItemCorrection) by a client that says it shows the phase (completeRound's `corrections`). Absent or false, the round has no correction phase, as before 1.7.0. A client that does not know the phase and resumes a round another device started with it can answer every item and complete it (completeRound without a body completes it as a round without the phase).
             * @default false
             */
            corrections?: boolean;
            /**
             * @description True opens a fix-it check instead of a round: the check of `fixItId`, or of the oldest open fix-it whose state is `ready` (getFixIts). 409 `conflict` when none can start.
             * @default false
             */
            fixItCheck?: boolean;
            /** @description With `fixItCheck`, the fix-it to check (the id of the item it was opened for). */
            fixItId?: components["schemas"]["ScenarioId"];
            /** @description What the client believes is open (1.7.0): `none`, or the id of the round it believes is open. When that is not so (another device started or finished a round, or the round expired and was settled), nothing is changed and the answer is 409 `open_round_mismatch` with the round that is open in `openRound` (absent when none is), so the client can resume it instead of abandoning it. Checked in the start's own conditional write, so a round another device opens a moment earlier is never closed by this start. A start whose `roundId` was already used returns that round (200) whatever this says, so a retried start is never refused. Absent: no condition, the open round is closed as before 1.7.0. */
            ifOpenRound?: string;
        };
        CompleteRoundRequest: {
            /**
             * @description True from a client that shows the correction phase: completing a round with corrections left is then refused (409 `corrections_pending`). Absent or false, a round with corrections left is completed as a round without the phase.
             * @default false
             */
            corrections?: boolean;
        };
        /**
         * @description `practice`: an ordinary round of new items. `fix_it_check`: the two items of one fix-it's check (startRound with `fixItCheck`). Open (x-open-enum): treat an unknown kind as `practice`.
         * @enum {string}
         */
        RoundKind: ("practice" | "fix_it_check") | (string & Record<never, never>);
        /** @description Where the next page starts: send back `nextCursor` as it came. It is the two offsets the page starts at, answers then module events, and is not signed: any offsets within the learner's own logs are accepted and read from there (a client only ever reads its own entries), and offsets past the end of either log are a 400. */
        RecordsCursor: string;
        ReviewRequest: {
            verdict: components["schemas"]["Verdict"];
            /** @description This review's number for the item (1, 2, ...; the review list's `attempts` + 1). The next number is always accepted, so a review can always be finished. A retry (a recorded attempt with the verdict recorded for it) returns what was recorded; a recorded attempt with the other verdict, or a skipped number, is 409 `attempt_out_of_step`. Each numbered attempt is logged exactly once up to the logging bound, the first 20 wrong ones (each try shows the answer): a wrong one past it is recorded and counted in `attempts` (and a retry of it replays it) but not logged. A right one is always recorded and logged, once, whatever its number. Absent (a client before 1.7.0): the next attempt, which cannot be told from its own retry, so a wrong one is logged at most once per item per learner day, and never past the first 20. */
            attempt?: number;
        };
        RoundStart: {
            round: components["schemas"]["Round"];
            /** @description The learner's previously open round, closed by this start. Absent when none was open. */
            closedRound?: components["schemas"]["RoundSummary"];
        };
        Round: {
            id: components["schemas"]["RoundId"];
            /**
             * @description `open`: answers are accepted. `expired`: past `expiresAt`, so answers are refused (409); from 1.7.0 an expired round is settled and closed as soon as it is read, so it is rarely seen. `closed`: recorded (a replayed start of a closed round).
             * @enum {string}
             */
            status: "open" | "expired" | "closed";
            /** Format: date-time */
            openedAt: string;
            /**
             * Format: date-time
             * @description 30 minutes after it opened. Answers after this are refused.
             */
            expiresAt: string;
            /** @description The zone in effect for the learner, which can differ from the one sent. */
            timeZone: components["schemas"]["TimeZone"];
            /** @description In the order to show them. A short pool gives fewer than 8. */
            items: components["schemas"]["RoundItem"][];
            /** @description Present exactly when the round was started with `corrections: true`. */
            corrections?: components["schemas"]["RoundCorrections"];
            /** @description What the round is. Absent before 1.7.0 (a practice round). */
            kind?: components["schemas"]["RoundKind"];
        };
        RoundItem: {
            scenario: components["schemas"]["Scenario"];
            /** @description Present once the item has been answered. */
            result?: components["schemas"]["RoundAnswerResult"];
            /** @description Present when the round has a correction phase and this item's first answer was wrong. */
            correction?: components["schemas"]["ItemCorrection"];
        };
        /** @description The round's correction phase. `answering`: some item has no first answer yet. `correcting`: every item has one, and `pending` lists the items to answer right again, in round order. `done`: nothing is left to correct; completeRound finishes the round. */
        RoundCorrections: {
            /** @enum {string} */
            phase: "answering" | "correcting" | "done";
            /** @description Items answered wrongly so far and not yet answered right again. */
            pending: components["schemas"]["ScenarioId"][];
        };
        ItemCorrection: {
            /** @enum {string} */
            status: "pending" | "corrected";
            /** @description Corrections recorded for this item so far. */
            attempts: number;
        };
        CorrectionRequest: {
            verdict: components["schemas"]["Verdict"];
            /** @description The try at correcting this item, from 1 (the item's `correction.attempts` + 1). The next number is always accepted, so an item can always be corrected while the round is open. A retry (a recorded attempt with the verdict recorded for it) returns what was recorded; a recorded attempt with the other verdict, or a skipped number, is 409 `attempt_out_of_step`. Each try shows the answer, so only the first 20 wrong ones are logged: a wrong one past them is recorded and counted in `correction.attempts` but not logged. A right one is always recorded and logged. */
            attempt: number;
        };
        CorrectionResult: {
            /** @description The verdict recorded for this attempt. */
            verdict: components["schemas"]["Verdict"];
            correct: boolean;
            answer: components["schemas"]["Verdict"];
            redFlags: components["schemas"]["RedFlag"][];
            explanation: string;
            /** @description The attempt this result records. */
            attempt: number;
            /** @description Always 0. A correction earns nothing; the answer was already shown. */
            xpAwarded: number;
            corrections: components["schemas"]["RoundCorrections"];
        };
        RoundAnswerResult: {
            /** @description The verdict that was recorded for this item. */
            verdict: components["schemas"]["Verdict"];
            correct: boolean;
            answer: components["schemas"]["Verdict"];
            redFlags: components["schemas"]["RedFlag"][];
            explanation: string;
            /** @description XP this answer earned when it was recorded (10, 15 or 20 for a right answer by tier, else 0). */
            xpAwarded: number;
            /** @description The item's difficulty, told once it is answered (1.9.0), so a client can say a hard one was caught when the item itself no longer carries it. */
            difficulty?: components["schemas"]["Difficulty"];
            /** @description The learner's level now, after this answer's XP. Present in the answerRoundItem response; absent on the answered items of a round (getCurrentRound, startRound). */
            level?: components["schemas"]["LevelProgress"];
            /** @description Present exactly when `level` is. */
            levelsGained?: components["schemas"]["LevelsGained"];
            /** @description Present exactly when `level` is. */
            module?: components["schemas"]["ModuleChange"];
            /** @description Present in the answerRoundItem response when the round has a correction phase: the phase after this answer. */
            corrections?: components["schemas"]["RoundCorrections"];
            /** @description Present exactly when the item was served as a spaced revisit (1.11.0): a premise the learner met at least 21 days before, back as another scenario about another company. Its first answer earns XP and enters the module's record (the score), but never the history condition for 80 or the new answers 100 needs. Only ever on a graded answer, so no response field says an item is one before it is answered (every item of a round of revisits is one, and a learner who recognises the story and remembers its earlier verdict knows its answer by design). A client that does not know it can ignore it. */
            revisit?: components["schemas"]["Revisit"];
        };
        /** @description What makes an item a spaced revisit (1.11.0). A premise comes back at most twice, never as a scenario or company the learner met for it, never while it is on the learner's fix-its or reviews, only once no round of new scenarios can be made for the learner, and then only in a round of revisits alone, whose kinds follow the round's drawn split whatever the module (docs/progression.md, Spaced revisits). In rounds, only in a module where the learner has answered enough new items of each kind; a fix-it check with no new pair left takes two (a returning pair). */
        Revisit: {
            /**
             * Format: date
             * @description The UTC date the learner last met any scenario of this premise.
             */
            lastSeenOn: string;
            /** @description Calendar days from `lastSeenOn` to the UTC date this item was served, at least 22 since the wait of 21 days runs from the end of `lastSeenOn`. Informational: nothing reads it. Date arithmetic fixed when the round began, not elapsed time: a client says "about three weeks ago" from the time elapsed when it shows the line, never an exact count of days. */
            daysSinceSeen: number;
        };
        /** @description What this first answer did to its module. */
        ModuleChange: {
            module: components["schemas"]["ScenarioType"];
            /** @description Absent while the score was not shown. */
            scoreBefore?: number;
            /** @description Absent while the score is not shown. */
            scoreAfter?: number;
            statusBefore: components["schemas"]["ModuleStatus"];
            statusAfter: components["schemas"]["ModuleStatus"];
            /** @description Whether the answer entered the module's record. Only the first answer to an item new to the learner, or to a spaced revisit (1.11.0), does; a fix-it check's answers never do. */
            counted: boolean;
            /** @description A wrong answer to a new item opened a fix-it for it. */
            fixItOpened: boolean;
            /** @description This answer completed a fix-it check with both of its items answered right, which closed the check's fix-it. False on the first of the two, whatever its answer, so nothing is told before both are graded. */
            fixItCleared: boolean;
        };
        /**
         * @description `counts`: every item answered before the round expired, with at least 6 new items, whatever their kinds; it earns the round bonuses, a streak day and the round achievements. A round with a correction phase also needs its corrections made before it expired. `too_few_fresh` and `too_small`: finished, but with fewer than 6 new items (or items). `abandoned`: not every item was answered in time (or, with a correction phase, not every correction was made in time). Answers earn their XP whatever the status.
         * @enum {string}
         */
        RoundStatus: "counts" | "too_few_fresh" | "too_small" | "abandoned";
        RoundSummary: {
            roundId: components["schemas"]["RoundId"];
            status: components["schemas"]["RoundStatus"];
            /** Format: date-time */
            closedAt: string;
            xp: {
                /** @description Paid as each answer was recorded. */
                answers: number;
                completionBonus: number;
                firstRoundBonus: number;
                total: number;
            };
            /** @description The learner's total XP after this round closed. */
            totalXp: number;
            level: components["schemas"]["LevelProgress"];
            /** @description Levels reached since the round opened, lowest first. */
            levelsGained: number[];
            calibration: components["schemas"]["Calibration"];
            streak: {
                /** @enum {string} */
                change: "extended" | "freeze_used" | "reset" | "already_counted" | "not_counted";
                days: number;
                longest: number;
                /**
                 * Format: date
                 * @description The missed local date the weekly freeze covered, when it was used.
                 */
                frozenDay?: string;
                /** @enum {integer} */
                milestone?: 3 | 7 | 30 | 100;
            };
            achievementsEarned: components["schemas"]["Achievement"][];
        };
        LevelProgress: {
            level: number;
            title: string;
            totalXp: number;
            xpIntoLevel: number;
            /** @description Absent at level 20. */
            xpForNextLevel?: number;
            /** @description Absent at level 20. */
            xpToNextLevel?: number;
            /** @description Of the way to the next level; 1 at level 20. */
            fraction: number;
        };
        /** @description Answers in signal detection terms. A rate is absent when no item of its class was answered, and the bias is absent until both classes were. */
        Calibration: {
            hits: number;
            misses: number;
            falseAlarms: number;
            correctRejections: number;
            hitRate?: number;
            falseAlarmRate?: number;
            /**
             * @description `cautious` flags genuine messages more often than it misses phishing, `trusting` the reverse, by more than a third.
             * @enum {string}
             */
            bias?: "cautious" | "balanced" | "trusting";
        };
        /** @enum {string} */
        AchievementId: "first_catch" | "clean_round" | "steady" | "week" | "month" | "level_head" | "no_overreach" | "triple_channel" | "domain_eye" | "cool_under_pressure" | "credential_guard" | "sender_check" | "comeback" | "reporter" | "certificate_earned";
        Achievement: {
            id: components["schemas"]["AchievementId"];
            name: string;
            criterion: string;
            earned: boolean;
        };
        Progression: {
            totalXp: number;
            /** @description One per module (email, voice, web), in that order; later releases add modules. */
            modules: components["schemas"]["ModuleScore"][];
            fixIts: {
                open: number;
                /** @description Open fix-its whose explanation the learner has not acknowledged. */
                seeWhy: number;
                /** @description Open fix-its whose check can start now (startRound with `fixItCheck`). */
                ready: number;
            };
            level: components["schemas"]["LevelProgress"];
            practice: components["schemas"]["Practice"];
            /** @description Present while the learner has an open round (open or expired). */
            openRound?: components["schemas"]["OpenRound"];
            streak: {
                /** @description 0 once the streak can no longer continue. */
                days: number;
                longest: number;
                /** @enum {string} */
                status: "not_started" | "done_today" | "due_today" | "freeze_pending" | "paused";
                freezeAvailableThisWeek: boolean;
            };
            /** @description The catalog in order, earned ones marked. Hidden achievements appear only once earned. */
            achievements: components["schemas"]["Achievement"][];
            byChannel: {
                email: components["schemas"]["ChannelAccuracy"];
                voice: components["schemas"]["ChannelAccuracy"];
                web: components["schemas"]["ChannelAccuracy"];
            };
            /** @description Per red flag category, the phishing round items carrying it that the learner answered (`seen`) and caught. Categories never seen are absent; weakest first. */
            byCategory: {
                category: components["schemas"]["IndicatorCategory"];
                seen: number;
                caught: number;
            }[];
            /** @description Over the learner's last 40 round answers. */
            calibration: components["schemas"]["Calibration"];
            today: {
                /** @description Correct reviews that still earn XP today. */
                reviewXpLeft: number;
                /** @description Analyses that still earn XP today. */
                analysisXpLeft: number;
            };
            timeZone: components["schemas"]["TimeZone"];
        };
        ChannelAccuracy: {
            answered: number;
            correct: number;
        };
        PoolFillResult: {
            /** @description New scenarios still needed before startRound can serve this learner a round; 0 means start now. Further fills, while accepted, make the round fuller and closer to the learner's level. */
            itemsNeeded: number;
        };
        ReviewItem: {
            scenario: components["schemas"]["Scenario"];
            /** Format: date-time */
            missedAt: string;
            /** @description Attempts at this review recorded so far (1.7.0): the next is `attempts` + 1, so a second device resumes from here instead of reusing a number. */
            attempts?: number;
        };
        ReviewResult: {
            /** @description The verdict graded (for a repeat of a correct review, the recorded one). */
            verdict: components["schemas"]["Verdict"];
            correct: boolean;
            answer: components["schemas"]["Verdict"];
            redFlags: components["schemas"]["RedFlag"][];
            explanation: string;
            xpAwarded: number;
            /** @description The learner's level now, after this review's XP. */
            level: components["schemas"]["LevelProgress"];
            levelsGained: components["schemas"]["LevelsGained"];
            /** @description The item's difficulty (1.9.0), as on a round's answer. */
            difficulty?: components["schemas"]["Difficulty"];
            /** @description The attempt this result was recorded as (1.7.0). */
            attempt?: number;
        };
        /** @description Levels this request reached, lowest first; empty when it crossed none, and for a repeat that earned nothing. Show a level-up when it is not empty. */
        LevelsGained: number[];
        /** @description Whether this learner can start a round that counts, in aggregate counts only (never per kind: they follow from what the learner has met and the pool holds, never from the kinds a round will draw). While a round is open, these counts say what starting another round now would do, whatever kinds its unanswered items hold: each counts as taking two scenarios of each kind in its channel (its own, and the pair its fix-it would then hold), so they never tell its kind, and startRound, addPracticePoolItem and their responses agree with them. They may read fewer than the learner will have once the round is answered, and fills made then only let a round start. */
        Practice: {
            /**
             * @description `ready`: startRound serves a round now. `preparing`: `itemsNeeded` more new scenarios are needed first; each addPracticePoolItem call generates one (10 to 30 seconds), as far as `fillsAvailable` allows today. `out_of_practice`: the learner has met every scenario that can be made for a class a round needs, and not enough spaced revisits are due for a round of them (1.11.0: `nextRevisitAt` says when they are), so no fill helps until then or until scenarios are added to the library; reviews of misses and the analyzer still earn XP (`today` in getProgression). From 1.11.0 a learner for whom no round of new scenarios can be made, now or by fills, is served rounds of spaced revisits, so `ready` can come with `freshRoundsLeft` 0.
             * @enum {string}
             */
            status: "ready" | "preparing" | "out_of_practice";
            /** @description New scenarios needed before startRound can serve a round; 0 when ready. */
            itemsNeeded: number;
            /** @description Fills (addPracticePoolItem) this learner's and everyone's `pool` limits still allow today, read now; 0 when either is used up until midnight UTC. Not a promise: other learners share the global limit. */
            fillsAvailable: number;
            /** @description About this many more rounds of 8 scenarios new to this learner can be made from the current library (in the pool or still to be generated): a round places items only in channels where both kinds are left (each place's kind is a coin drawn after its channel, between the items of each kind it was given in advance), so this counts the scenarios that could stand there. Usually a few fewer, since a round's coins can use up one kind of a channel first. 0 when out of practice, and from 1.11.0 also when only spaced revisits are left (`status` says whether one is due). */
            freshRoundsLeft: number;
            /** @description Fix-it checks startRound with `fixItCheck` can open now (1.7.0). The items held for them are not counted as practice left, so `out_of_practice` with checks ready means the way forward is a check. */
            fixItChecksReady?: number;
            /**
             * Format: date-time
             * @description With `out_of_practice` only (1.11.0): the earliest time enough spaced revisits come due for a round of them, with the pool and the learner's fix-its and reviews as they are now. Absent when none will.
             */
            nextRevisitAt?: string;
        };
        /** @description The learner's open round, without its items (getCurrentRound has them). */
        OpenRound: {
            id: components["schemas"]["RoundId"];
            /**
             * @description `open`: resume it with getCurrentRound. `expired`: past `expiresAt`, answers are refused; starting a new round closes it.
             * @enum {string}
             */
            status: "open" | "expired";
            /** Format: date-time */
            openedAt: string;
            /** Format: date-time */
            expiresAt: string;
            itemCount: number;
            answered: number;
            /** @description Present exactly when the round has a correction phase. */
            corrections?: components["schemas"]["RoundCorrections"];
            /** @description What the round is. Absent before 1.7.0 (a practice round). */
            kind?: components["schemas"]["RoundKind"];
        };
        /**
         * @description `not_shown`: fewer than 4 new phishing or 4 new genuine answers in the module's record, so no score yet. `in_progress`: a score below the pass mark (or at it while the whole history does not beat guessing by enough). `proficient`: the score is at or above the pass mark (80) and, over every new item ever answered in the module, the share of phishing caught minus the share of genuine flagged is at least 0.5 (until then the score shows at most 79, so a score of 80 or more always means proficient). `mastered`: the module reached 100 while proficient, with no item of the module left unanswered in the open round; the status stays for the module's current cycle even if a later slip lowers the score (refresh cycles come in a later release). Open (x-open-enum): a later release adds statuses for refreshes; show an unknown one as `in_progress`.
         * @enum {string}
         */
        ModuleStatus: ("not_shown" | "in_progress" | "proficient" | "mastered") | (string & Record<never, never>);
        /** @description A module's score from its record: the learner's last 8 new phishing and last 8 new genuine first answers in the module's channel, in rounds (from 1.11.0 a spaced revisit's first answer enters it too, never the history). Score = 100 x (share of phishing caught - share of genuine flagged) x (the smaller count / 8), rounded down and never below 0, shown from 4 of each. 100 also needs at least 2 right answers to medium or hard items (tier 2 or 3) of each kind in the module's cycle, the last 8 new first answers of each kind right (1.11.0: revisits never count for it) and no open fix-it in the module; until then it shows as 87. While the whole history (new items' first answers in rounds) does not beat guessing by 0.5 it shows at most 79. The score never changes with time; a right first answer never lowers it and a wrong one never raises it. */
        ModuleScore: {
            module: components["schemas"]["ScenarioType"];
            /** @description Email, Phone calls or Sign-in pages. */
            name: string;
            /** @description Absent while the status is `not_shown`. */
            score?: number;
            status: components["schemas"]["ModuleStatus"];
            /** @description The score at which a module is proficient (80). */
            passMark: number;
            /** @description New answers still needed, of both kinds together, before the score shows; 0 once it does. */
            answersToShow: number;
            /** @description The answers the score is computed from, oldest first. */
            record: {
                phishing: components["schemas"]["RecordAnswer"][];
                genuine: components["schemas"]["RecordAnswer"][];
            };
            /** @description Every new item ever answered in the module, for the pass mark's history condition. Spaced revisits are not in it. */
            history: {
                phishingAnswered: number;
                phishingCaught: number;
                genuineAnswered: number;
                genuineFlagged: number;
            };
            /** @description The whole history beats guessing by at least 0.5. */
            historyBarMet: boolean;
            /** @description The module shows less than its record alone scores: 87 for a clean record (see `capReasons`), or 79 while the history condition is unmet. */
            capped: boolean;
            /** @description What stands between the module and Mastered now, in this order: `record_not_full` (fewer than 8 of a kind), `recent_mistakes` (a wrong answer still in the record), `harder_items_needed` (fewer than 2 right answers to medium or hard items of a kind), `new_answers_needed` (1.10.0: once spaced revisits entered the record, fewer than the last 8 new first answers of a kind right), `open_fix_its`, `history_below_bar`, `answers_pending` (the open round still holds items of the module). Empty when nothing does. */
            capReasons: components["schemas"]["CapReason"][];
            /** @description The counts behind `capReasons`, per kind. */
            missing: {
                /** @description New phishing answers needed to fill the record. */
                phishingAnswers: number;
                genuineAnswers: number;
                /** @description Wrong answers in the record; each leaves after 8 newer ones of its kind. */
                phishingMistakes: number;
                genuineMistakes: number;
                /** @description More right answers to medium or hard phishing items the module needs. */
                harderPhishing: number;
                harderGenuine: number;
                /** @description More new phishing first answers right in a row that 100 needs (1.11.0; spaced revisits never count for it). */
                newPhishing?: number;
                newGenuine?: number;
            };
            openFixIts: number;
            /** Format: date-time */
            firstProficientAt?: string;
            /** Format: date-time */
            masteredAt?: string;
            /**
             * Format: date-time
             * @description The last new answer recorded in the module.
             */
            lastEvidenceAt?: string;
            rulesVersion: number;
        };
        /**
         * @description Open (x-open-enum) - a later release adds reasons (a refresh that is due); show an unknown one generically.
         * @enum {string}
         */
        CapReason: ("record_not_full" | "recent_mistakes" | "harder_items_needed" | "new_answers_needed" | "open_fix_its" | "history_below_bar" | "answers_pending") | (string & Record<never, never>);
        /**
         * @description `wrong`: answered wrongly. `unanswered`: left unanswered when its round closed. `review`: a miss that was waiting for review when modules were introduced. Open (x-open-enum).
         * @enum {string}
         */
        FixItCause: ("wrong" | "unanswered" | "review") | (string & Record<never, never>);
        /**
         * @description `see_why`: the learner has not yet acknowledged the explanation. `waiting`: seen; its check can start from the learner's next day, at least 8 hours after the mistake (or its last failed check). `ready`: a fix-it check can start now (startRound with `fixItCheck`). `waiting_for_content`: seen, but no pair for its check is left for the learner now: no pair of new items, and (1.11.0) no returning pair of spaced revisits due, until the library grows or they come due. Open (x-open-enum): a later release adds states; show an unknown one as `waiting`.
         * @enum {string}
         */
        FixItState: ("see_why" | "waiting" | "ready" | "waiting_for_content") | (string & Record<never, never>);
        RecordAnswer: {
            /** @description Caught, for phishing; cleared, for genuine. */
            correct: boolean;
            tier: number;
            /** @description True for a spaced revisit's first answer (1.11.0); absent otherwise. */
            revisit?: boolean;
        };
        /** @description A mistake to learn from, and what it waits for (`state`, FixItState). */
        FixIt: {
            /** @description The item the fix-it was opened for. */
            id: components["schemas"]["ScenarioId"];
            module: components["schemas"]["ScenarioType"];
            /** @description The item's answer (what the learner got wrong). Its check holds one item of each kind, in random order, so this predicts nothing about the check. */
            kind: components["schemas"]["Verdict"];
            /** @description For phishing, the request its ask makes, which the similar item shares when the library has one. */
            category?: components["schemas"]["IndicatorCategory"];
            cause: components["schemas"]["FixItCause"];
            /** @description The learner's first answer. Absent when it was left unanswered. */
            verdict?: components["schemas"]["Verdict"];
            roundId?: components["schemas"]["RoundId"];
            /** Format: date-time */
            openedAt: string;
            /** Format: date-time */
            seenAt?: string;
            state: components["schemas"]["FixItState"];
            /** @description Checks of it not passed. */
            failedAttempts: number;
            scenario: components["schemas"]["Scenario"];
            answer: components["schemas"]["Verdict"];
            redFlags: components["schemas"]["RedFlag"][];
            explanation: string;
        };
        FixItList: {
            items: components["schemas"]["FixIt"][];
            /** @description Every open fix-it, listed or not. */
            total: number;
        };
        LearnerRecords: {
            /** @enum {integer} */
            formatVersion: 1;
            /** Format: date-time */
            generatedAt: string;
            /** @description What the records are and are not, to be kept with any copy of them. */
            statement: string;
            passMark: number;
            rulesVersion: number;
            /** @description One per module; later releases add modules. */
            modules: components["schemas"]["ModuleRecordExport"][];
            /** @description This page of the answers recorded, in order (`seq`); never edited. */
            answers: components["schemas"]["AnswerRecord"][];
            /** @description This page of the module events recorded, in order (`seq`); never edited. */
            moduleEvents: components["schemas"]["ModuleEventRecord"][];
            /** @description The `cursor` of the next page; absent once both logs are read to the end. */
            nextCursor?: components["schemas"]["RecordsCursor"];
        };
        ModuleRecordExport: {
            module: components["schemas"]["ScenarioType"];
            name: string;
            score?: number;
            /** @description The status as getProgression shows it. With `lms.successStatus` it has one exact relation: `not_shown` goes with `unknown`, `in_progress` with `failed`, `proficient` with `passed`, and `mastered` with either, because Mastered is a badge kept through a later slip while `successStatus` follows the live score (passed at the pass mark or above). An LMS reads `lms`; `mastered` is true exactly when `status` is `mastered`. */
            status: components["schemas"]["ModuleStatus"];
            passMark: number;
            /** @description The Mastered badge: the module reached 100 this cycle. It stays when a later slip lowers the score, so it is an achievement beside the score, never a pass or fail (`lms.successStatus` follows the score alone). */
            mastered: boolean;
            /** Format: date-time */
            firstProficientAt?: string;
            /** Format: date-time */
            masteredAt?: string;
            /** Format: date-time */
            lastEvidenceAt?: string;
            /** @description The module as an LMS reads it. SCORM 2004: cmi.score.raw, min, max and scaled, cmi.scaled_passing_score, cmi.success_status, cmi.completion_status. xAPI and cmi5: result.score (raw, min, max, scaled), result.success (passed), result.completion (completed), masteryScore. LTI AGS: scoreGiven, scoreMaximum, activityProgress (Completed when completed). Score fields are absent while the score is not shown. */
            lms: {
                scoreRaw?: number;
                /** @enum {integer} */
                scoreMin: 0;
                /** @enum {integer} */
                scoreMax: 100;
                scoreScaled?: number;
                scaledPassingScore: number;
                /**
                 * @description `passed` exactly when `scoreRaw` is at least the pass mark (`scaledPassingScore`), as an LMS that compares the two would decide; `failed` below it; `unknown` while no score is shown.
                 * @enum {string}
                 */
                successStatus: "passed" | "failed" | "unknown";
                /**
                 * @description `completed` once the record holds 8 answers of each kind.
                 * @enum {string}
                 */
                completionStatus: "completed" | "incomplete";
            };
        };
        AnswerRecord: {
            seq: number;
            roundId?: components["schemas"]["RoundId"];
            itemId: components["schemas"]["ScenarioId"];
            templateId: string;
            module: components["schemas"]["ScenarioType"];
            kind: components["schemas"]["Verdict"];
            tier: number;
            phase: components["schemas"]["AnswerPhase"];
            verdict?: components["schemas"]["Verdict"];
            correct: boolean;
            /** @description The item was new to the learner when served. */
            new: boolean;
            /** @description The answer entered its module's record. */
            counted: boolean;
            /** @description For a correction or a review, its attempt number. */
            attempt?: number;
            /** @description The fix-it whose check served this item. */
            fixItId?: components["schemas"]["ScenarioId"];
            /** Format: date-time */
            at: string;
            /** @description Measured by the server, for first answers. */
            seconds?: number;
            rulesVersion: number;
            /** @description Present when the item was served as a spaced revisit (1.11.0); `new` is then false and, in a round, a first answer's `counted` true. */
            revisit?: components["schemas"]["Revisit"];
        };
        /**
         * @description `first`: the first answer in a round (scored when `counted`). `correction`: answered again in the round's correction phase (never scored). `unanswered`: left unanswered when the round closed (scored as wrong when `counted`). `review`: a review of a past miss (a wrong one is recorded once a day). Open (x-open-enum): keep an entry of an unknown phase as it is.
         * @enum {string}
         */
        AnswerPhase: ("first" | "correction" | "unanswered" | "review") | (string & Record<never, never>);
        /**
         * @description Open (x-open-enum): a later release adds refresh and milestone events; keep an event of an unknown kind as it is.
         * @enum {string}
         */
        ModuleEventKind: ("status_changed" | "fix_it_opened" | "fix_it_seen" | "fix_it_failed" | "fix_it_cleared") | (string & Record<never, never>);
        ModuleEventRecord: {
            seq: number;
            kind: components["schemas"]["ModuleEventKind"];
            module: components["schemas"]["ScenarioType"];
            /** Format: date-time */
            at: string;
            /** @description The module's score after the event; absent while not shown. */
            score?: number;
            status: components["schemas"]["ModuleStatus"];
            previousStatus?: components["schemas"]["ModuleStatus"];
            passMark: number;
            rulesVersion: number;
            roundId?: components["schemas"]["RoundId"];
            /** @description The item the event is about; for a fix-it check's result, its similar item. */
            itemId?: components["schemas"]["ScenarioId"];
            fixItId?: components["schemas"]["ScenarioId"];
            /** @description For a fix-it check's result, its item of the other kind. */
            contrastItemId?: components["schemas"]["ScenarioId"];
        };
        WaitlistRequest: {
            /**
             * Format: email
             * @description An ASCII address, local part at most 64 characters, on a domain with at least two labels. Surrounding whitespace is ignored and the address is compared and stored in lower case, so the same address in another case is the same entry.
             */
            email: string;
            consentVersion: components["schemas"]["WaitlistConsentVersion"];
            source?: components["schemas"]["WaitlistSource"];
            /** @description Leave out or send empty. A form field people never see; a request that fills it is answered and counted like any other and stores no address. */
            website?: string;
            interest?: components["schemas"]["WaitlistInterest"];
        };
        /**
         * @description Since 1.12.0. The offer the visitor asks to hear about, on a list of its own: `teams` (PhishAI for teams) or `brand_watch` (the impersonation check). Omitted for the waitlist. An API before 1.12.0 refuses it with 409 `signup_open`, or with 400 in waitlist mode.
         * @enum {string}
         */
        WaitlistInterest: "teams" | "brand_watch";
        /**
         * @description Which consent text the visitor agreed to, recorded with the entry. The text of each version is kept with the site (frontend/src/features/waitlist/consent.ts). A new text is a new value, added to the contract before the site shows it. `2026-11-25` is the waitlist's, `2026-12-27` (1.12.0) the interest lists'.
         * @enum {string}
         */
        WaitlistConsentVersion: "2026-11-25" | "2026-12-27";
        /**
         * @description Where the visitor came from, coarsely, as the site maps the `utm_medium` of the address the visitor arrived with onto these values (an unrecognised medium is `other`): never a campaign or source name, a referrer or anything else. Omitted when the address has no `utm_medium`.
         * @enum {string}
         */
        WaitlistSource: "direct" | "search" | "social" | "ads" | "email" | "referral" | "other";
        WaitlistReceipt: {
            /** @enum {string} */
            status: "received";
        };
        /** @description The id of a member, an invitation or an assignment, random and meaningless outside its team. */
        TeamEntityId: string;
        /**
         * @description `owner`: exactly one, and the only one who changes roles, renames, transfers or deletes the team. `manager`: sees the report, invites, assigns training, removes members. `member`: sees their own part only.
         * @enum {string}
         */
        TeamRole: "owner" | "manager" | "member";
        /**
         * @description Which text the person was shown, before joining, about what the team's managers will and will not see, recorded with their membership. The text of each version is kept with the site (frontend/src/features/team/disclosure.ts). A new text is a new value, added to the contract before the site shows it.
         * @enum {string}
         */
        TeamDisclosureVersion: "2026-12-27";
        /**
         * Format: date
         * @description A calendar day in the team's time zone.
         */
        TeamDate: string;
        /** @description A name a person typed, for a team or for themselves. Leading, trailing and repeated spaces are removed; control characters, and invisible ones that hide or reorder text or would leave the name blank, are refused. Untrusted text, like scenario content: show it as text. */
        TeamName: string;
        /** @description What makes an invitation link work. Opaque. */
        TeamInvitationSecret: string;
        MyTeam: {
            team?: components["schemas"]["TeamMembership"];
        };
        TeamMembership: {
            name: components["schemas"]["TeamName"];
            /** @description The IANA time zone every date of the team is in, from the browser that created it. */
            timeZone: string;
            createdOn: components["schemas"]["TeamDate"];
            /** @description Who can see the team's report, the owner first. */
            managers: components["schemas"]["TeamManager"][];
            me: components["schemas"]["TeamMe"];
            /** @description The caller's own training periods, the latest due first. */
            training: components["schemas"]["MyTraining"][];
        };
        TeamManager: {
            name: components["schemas"]["TeamName"];
            role: components["schemas"]["TeamRole"];
        };
        TeamMe: {
            id: components["schemas"]["TeamEntityId"];
            name: components["schemas"]["TeamName"];
            role: components["schemas"]["TeamRole"];
            joinedOn: components["schemas"]["TeamDate"];
            /** @description As `TeamMemberRecord.rounds`, what the managers see. */
            rounds: number;
            lastActiveOn?: components["schemas"]["TeamDate"];
            disclosureVersion: components["schemas"]["TeamDisclosureVersion"];
        };
        /**
         * @description `done`: enough rounds by the due date. `done_late`: enough rounds, after it (an assignment that does not repeat only: in a repeating one, a round after the due date counts for the next period). `to_do`: not enough yet, and the due date has not passed. `not_done`: the due date passed without them. `not_expected`: the person joined after the due date.
         * @enum {string}
         */
        TeamTrainingStatus: "done" | "done_late" | "to_do" | "not_done" | "not_expected";
        /** @enum {string} */
        TeamRepeat: "once" | "monthly" | "quarterly" | "yearly";
        MyTraining: {
            periodId: components["schemas"]["TeamPeriodId"];
            rounds: number;
            /** @description Rounds that count so far, at most `rounds`. Managers do not see it. */
            roundsDone: number;
            repeat: components["schemas"]["TeamRepeat"];
            startsOn: components["schemas"]["TeamDate"];
            dueOn: components["schemas"]["TeamDate"];
            status: components["schemas"]["TeamTrainingStatus"];
            completedOn?: components["schemas"]["TeamDate"];
        };
        /** @description One period of one assignment; the assignment's id and the period's number. */
        TeamPeriodId: string;
        TeamReport: {
            name: components["schemas"]["TeamName"];
            timeZone: string;
            /** Format: date-time */
            generatedAt: string;
            today: components["schemas"]["TeamDate"];
            /** @description How far back the report goes: two years, or the day the team was created. Older rounds and training periods are no longer kept. */
            since: components["schemas"]["TeamDate"];
            /** @description The owner, then the managers, then the members, each by name. */
            members: components["schemas"]["TeamMemberRecord"][];
            /** @description Every training period that has started, the latest due first. */
            training: components["schemas"]["TeamTrainingPeriod"][];
            accuracy: components["schemas"]["TeamAccuracy"];
        };
        /** @description Everything a manager can see about one person. A field added here is a new `TeamDisclosureVersion`: people agreed to the list as it was (frontend/scripts/team-disclosure.test.ts holds the text to these fields). */
        TeamMemberRecord: {
            id: components["schemas"]["TeamEntityId"];
            name: components["schemas"]["TeamName"];
            role: components["schemas"]["TeamRole"];
            joinedOn: components["schemas"]["TeamDate"];
            /** @description Full practice rounds started and finished since joining, within the time the report covers (`since`). A round counts here exactly when it earns its completion bonus. */
            rounds: number;
            /** @description The last day the person finished such a round. Absent before the first. */
            lastActiveOn?: components["schemas"]["TeamDate"];
            /** @description One entry per training period of the report, in its order. */
            training: components["schemas"]["TeamTrainingRecord"][];
        };
        TeamTrainingRecord: {
            periodId: components["schemas"]["TeamPeriodId"];
            status: components["schemas"]["TeamTrainingStatus"];
            /** @description The day of the round that completed it. Present when done. */
            completedOn?: components["schemas"]["TeamDate"];
        };
        TeamTrainingPeriod: {
            id: components["schemas"]["TeamPeriodId"];
            assignmentId: components["schemas"]["TeamEntityId"];
            rounds: number;
            repeat: components["schemas"]["TeamRepeat"];
            startsOn: components["schemas"]["TeamDate"];
            dueOn: components["schemas"]["TeamDate"];
            /** @description Whether the assignment is over (its only due date passed, or it was ended), so no further period follows. */
            ended: boolean;
            /** @description How many people now in the team this period applies to. */
            expected: number;
            /** @description How many of them have done it, late or not. */
            done: number;
        };
        /** @description The team's accuracy, one figure a month: the average of each person's own share of right first answers, everyone counting the same however much they practised, so it is never mostly one person's. A month appears once it is over and its figure can no longer change, so no two looks at the report, and nobody's leaving, can be compared to work out one person's answers. */
        TeamAccuracy: {
            /** @description A month with fewer people practising has no `percent`. */
            minimumPeople: number;
            months: components["schemas"]["TeamAccuracyMonth"][];
        };
        TeamAccuracyMonth: {
            month: string;
            percent?: number;
        };
        TeamInvitations: {
            seats: components["schemas"]["TeamSeats"];
            /** @description Newest first. */
            invitations: components["schemas"]["TeamInvitation"][];
        };
        TeamSeats: {
            used: number;
            /** @description The most people a team may have in this environment. Never removes anyone when it falls. */
            limit: number;
        };
        TeamInvitation: {
            id: components["schemas"]["TeamEntityId"];
            /** @description The manager's own note of who the link is for. Never shown to them. */
            label?: components["schemas"]["TeamName"];
            createdOn: components["schemas"]["TeamDate"];
            /** Format: date-time */
            expiresAt: string;
            maxUses: number;
            /** @description How many times someone joined with it. A person who leaves and joins again uses it twice, so this is not a count of people. */
            uses: number;
        };
        TeamInvitationCreated: {
            token: components["schemas"]["TeamInvitationSecret"];
            invitation: components["schemas"]["TeamInvitation"];
        };
        TeamInvitationPreview: {
            name: components["schemas"]["TeamName"];
            /** @description The name the team's owner gave themselves. */
            owner: components["schemas"]["TeamName"];
            /**
             * @description Whether the caller is already in this team, or in another one, which they would have to leave first.
             * @enum {string}
             */
            membership: "none" | "this_team" | "other_team";
        };
        TeamActivityCursor: string;
        /**
         * @description Open (x-open-enum): a client shows a kind it does not know as a change to the team.
         * @enum {string}
         */
        TeamActivityKind: ("team_created" | "team_renamed" | "invitation_created" | "invitation_revoked" | "member_joined" | "member_renamed" | "member_left" | "member_removed" | "role_changed" | "ownership_transferred" | "assignment_created" | "assignment_ended") | (string & Record<never, never>);
        TeamActivity: {
            entries: components["schemas"]["TeamActivityEntry"][];
            nextBefore?: components["schemas"]["TeamActivityCursor"];
        };
        TeamActivityEntry: {
            /** @description Which change this was, counting from 1. */
            number: number;
            kind: components["schemas"]["TeamActivityKind"];
            /** Format: date-time */
            at: string;
            /** @description Who did it. Absent when they have left the team. */
            actor?: components["schemas"]["TeamName"];
            /** @description Whom it was done to, when that is someone else still in the team. */
            subject?: components["schemas"]["TeamName"];
            role?: components["schemas"]["TeamRole"];
            rounds?: number;
            dueOn?: components["schemas"]["TeamDate"];
            repeat?: components["schemas"]["TeamRepeat"];
            maxUses?: number;
        };
        CreateTeamRequest: {
            name: components["schemas"]["TeamName"];
            displayName: components["schemas"]["TeamName"];
            timeZone: components["schemas"]["TimeZone"];
            disclosureVersion: components["schemas"]["TeamDisclosureVersion"];
        };
        TeamInvitationToken: {
            token: components["schemas"]["TeamInvitationSecret"];
        };
        JoinTeamRequest: {
            token: components["schemas"]["TeamInvitationSecret"];
            /** @description The name the team's managers will see. PhishAI does not check it. */
            displayName: components["schemas"]["TeamName"];
            disclosureVersion: components["schemas"]["TeamDisclosureVersion"];
        };
        TeamDisplayNameRequest: {
            displayName: components["schemas"]["TeamName"];
        };
        RenameTeamRequest: {
            name: components["schemas"]["TeamName"];
        };
        CreateTeamInvitationRequest: {
            label?: components["schemas"]["TeamName"];
            expiresInDays: number;
            maxUses: number;
        };
        CreateTeamAssignmentRequest: {
            rounds: number;
            /** @description The first due date, from today to a year ahead (400 otherwise). */
            dueOn: components["schemas"]["TeamDate"];
            repeat: components["schemas"]["TeamRepeat"];
        };
        SetTeamRoleRequest: {
            /** @enum {string} */
            role: "manager" | "member";
        };
        TransferTeamRequest: {
            memberId: components["schemas"]["TeamEntityId"];
        };
        /**
         * @description Whose limit refused the call. `user`: this caller used its own limit (the account, or for `waitlist` the network the request came from). `team` (1.13.0): the people in the caller's team together used the team's share of the shared limit, returned only to a person in a team. `global`: everyone together used the shared limit, whatever this caller used.
         *
         *     Open (x-open-enum) since 1.13.0. Every site since 1.8.0 reads a problem whose scope it does not know as one that does not say whose limit it was, and never refuses it.
         * @enum {string}
         */
        QuotaScope: ("user" | "team" | "global") | (string & Record<never, never>);
        /**
         * @description What went wrong, the most specific signal of a problem (branch on the HTTP status first). `corrections_pending`, `attempt_out_of_step` and `open_round_mismatch` (1.7.0) are described where they are returned; `signup_open` and `waitlist_full` (1.8.0) are returned only by joinWaitlist; `already_in_team`, `team_full` and `invitation_not_valid` (1.13.0) only by the team operations.
         *
         *     Open (x-open-enum) since 1.8.0, like IndicatorCategory: a minor version may add a code, returned only by an operation of that version or later. A client must not reject a problem whose code it does not know: it treats it as a problem without a known code (by its HTTP status, then a generic message).
         * @enum {string}
         */
        ProblemCode: ("validation_error" | "unauthenticated" | "not_found" | "conflict" | "content_blocked" | "quota_exceeded" | "upstream_error" | "internal_error" | "service_unavailable" | "pool_exhausted" | "out_of_practice" | "corrections_pending" | "attempt_out_of_step" | "open_round_mismatch" | "signup_open" | "waitlist_full" | "already_in_team" | "team_full" | "invitation_not_valid") | (string & Record<never, never>);
        /**
         * @description Which daily limit a quota_exceeded problem names. `model` counts generateScenario and analyzeMessage together; `audio` counts speech synthesis that runs (cached audio is free); `pool` counts paid calls for the shared practice pool (addPracticePoolItem, and the scheduled filler's fills and voice clips under its own cap); `waitlist` (1.8.0) counts joinWaitlist requests, per network and across everyone.
         *
         *     Open (x-open-enum) since 1.8.0, as ProblemCode: a client must not reject a problem whose quota kind it does not know.
         * @enum {string}
         */
        QuotaKind: ("model" | "audio" | "pool" | "waitlist") | (string & Record<never, never>);
        Problem: {
            /** @description URN of the form urn:phishai:problem:<code>. */
            type: string;
            title: string;
            status: number;
            code: components["schemas"]["ProblemCode"];
            detail?: string;
            requestId?: string;
            /** @description Present exactly when `code` is `quota_exceeded`: which daily limit refused the call. Nothing was counted. */
            quota?: {
                kind: components["schemas"]["QuotaKind"];
                scope: components["schemas"]["QuotaScope"];
            };
            /** @description Present exactly when `code` is `pool_exhausted` (status `preparing`: how many new scenarios are needed and how many fills today's limits allow) or `out_of_practice` (status `out_of_practice`), as getProgression reports it. */
            practice?: components["schemas"]["Practice"];
            /** @description Present exactly when `code` is `attempt_out_of_step`: how many attempts at the review or correction are recorded, so the next is `attempts` + 1. */
            attempts?: number;
            /** @description Present when `code` is `open_round_mismatch` and a round is open: the round to resume (getCurrentRound), or to name in `ifOpenRound` to replace it. */
            openRound?: components["schemas"]["OpenRound"];
        };
        GatewayError: {
            message: string;
        };
    };
    responses: {
        /** @description RFC 9457 problem details. Never contains internal error text or request content. */
        Problem: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description Produced by the API Gateway JWT authorizer, or by the application if the token has no subject. */
        Unauthorized: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["GatewayError"];
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description Either a daily quota is used up (problem details with code `quota_exceeded`, a `quota` member saying which limit refused the call, and a `Retry-After` header) or API Gateway throttled the request (`GatewayError`). */
        TooManyRequests: {
            headers: {
                /** @description Seconds until the quota resets. Present for `quota_exceeded`. */
                "Retry-After"?: number;
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
                "application/json": components["schemas"]["GatewayError"];
            };
        };
        /** @description Either storage stayed busy through the server's retries (problem details with code `service_unavailable` and a `Retry-After` header; nothing was saved, and nothing was counted unless `detail` says a daily limit had already counted the request, as for addPracticePoolItem's generated item and joinWaitlist) or API Gateway could not reach the application (`GatewayError`), in which case what the application did is unknown. */
        ServiceUnavailable: {
            headers: {
                /** @description Seconds to wait before retrying. Present for `service_unavailable`. */
                "Retry-After"?: number;
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
                "application/json": components["schemas"]["GatewayError"];
            };
        };
    };
    parameters: {
        ScenarioId: components["schemas"]["ScenarioId"];
        RoundId: components["schemas"]["RoundId"];
        ItemId: components["schemas"]["ScenarioId"];
        MemberId: components["schemas"]["TeamEntityId"];
        InvitationId: components["schemas"]["TeamEntityId"];
        AssignmentId: components["schemas"]["TeamEntityId"];
    };
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    listDemoScenarios: {
        parameters: {
            query: {
                type: components["schemas"]["ScenarioType"];
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Scenarios with the answer withheld. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        scenarios: components["schemas"]["Scenario"][];
                    };
                };
            };
            400: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    submitDemoAttempt: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                scenarioId: components["parameters"]["ScenarioId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AttemptRequest"];
            };
        };
        responses: {
            /** @description Graded result. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AttemptResult"];
                };
            };
            400: components["responses"]["Problem"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    joinWaitlist: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WaitlistRequest"];
            };
        };
        responses: {
            /** @description Received. The same answer whether the address was new, already on the list, or the request filled the hidden field. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WaitlistReceipt"];
                };
            };
            400: components["responses"]["Problem"];
            /** @description `signup_open`: sign up is open in this environment, so there is no waitlist. `waitlist_full`: the list has admitted its maximum number of joins. Nothing was stored. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    generateScenario: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    type: components["schemas"]["ScenarioType"];
                };
            };
        };
        responses: {
            /** @description New scenario with the answer withheld. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Scenario"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            422: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            502: components["responses"]["Problem"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    submitAttempt: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                scenarioId: components["parameters"]["ScenarioId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AttemptRequest"];
            };
        };
        responses: {
            /** @description Graded result. Only the first submission is recorded; a repeat returns that first result, whose `verdict` shows what was recorded. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AttemptResult"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    createScenarioAudio: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                scenarioId: components["parameters"]["ScenarioId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Audio location. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        /** Format: uri */
                        url: string;
                        /** @description Upper bound on how long the URL works. It can stop working sooner (when the credentials that signed it expire), so a client that gets 403 from it requests a new one. */
                        expiresInSeconds: number;
                    };
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description The scenario is not a voice scenario. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            502: components["responses"]["Problem"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getProgress: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Progress computed from recorded attempts. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Progress"];
                };
            };
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    analyzeMessage: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    /** @enum {string} */
                    kind: "email" | "sms" | "url";
                    content: string;
                };
            };
        };
        responses: {
            /** @description Assessment. The submitted content is not stored. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Analysis"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            422: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            502: components["responses"]["Problem"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    startRound: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartRoundRequest"];
            };
        };
        responses: {
            /** @description The round with this id already existed; nothing was changed. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RoundStart"];
                };
            };
            /** @description Round started. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RoundStart"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            /** @description `pool_exhausted`: the pool holds too few scenarios this learner has not seen yet. The `practice` member says how many new scenarios are needed before a round can start and how many fills today's limits allow. `out_of_practice`: the learner has met every scenario that can be made for one of the classes a round needs, so no fill can help until new premises are added to the scenario library; show it as its own state, not an error (`practice.fixItChecksReady` says how many fix-it checks can still start). `conflict`: `fixItCheck` was asked and no check can start. `open_round_mismatch`: `ifOpenRound` did not hold; `openRound` is the round that is open. Nothing was changed. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getCurrentRound: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The open round. Unanswered items carry no answer. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Round"];
                };
            };
            401: components["responses"]["Unauthorized"];
            /** @description No round is open. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    answerRoundItem: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                roundId: components["parameters"]["RoundId"];
                itemId: components["parameters"]["ItemId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AttemptRequest"];
            };
        };
        responses: {
            /** @description Graded result. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RoundAnswerResult"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description The round expired or closed before this item was answered. Nothing was recorded. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    answerRoundItemCorrection: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                roundId: components["parameters"]["RoundId"];
                itemId: components["parameters"]["ItemId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CorrectionRequest"];
            };
        };
        responses: {
            /** @description Graded correction. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CorrectionResult"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description `conflict`: the round has no correction phase, not every item has its first answer yet, the item's first answer was right, or the round expired or closed. `attempt_out_of_step`: `attempt` names a recorded attempt with the other verdict, or skips a number; `attempts` says how many are recorded. Nothing was recorded. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    completeRound: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                roundId: components["parameters"]["RoundId"];
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["CompleteRoundRequest"];
            };
        };
        responses: {
            /** @description The round's summary. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RoundSummary"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description `corrections_pending`: items answered wrongly in this round must be answered right again first (the round's `corrections.pending`). Nothing was changed. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    addPracticePoolItem: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description A scenario was added to the pool. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PoolFillResult"];
                };
            };
            401: components["responses"]["Unauthorized"];
            /** @description `conflict`: the pool already holds a full round for this learner at their level. `out_of_practice`: no scenario the learner has not met is left to generate. Nothing was counted. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            422: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            502: components["responses"]["Problem"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    createPoolItemAudio: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                itemId: components["parameters"]["ItemId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Audio location. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        /** Format: uri */
                        url: string;
                        /** @description Upper bound on how long the URL works. It can stop working sooner (when the credentials that signed it expire), so a client that gets 403 from it requests a new one. */
                        expiresInSeconds: number;
                    };
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description The item is not a voice scenario. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            502: components["responses"]["Problem"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getProgression: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The learner's progression, in the time zone stored for them. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Progression"];
                };
            };
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    listReviewItems: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Review items with the answer withheld. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        items: components["schemas"]["ReviewItem"][];
                    };
                };
            };
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    answerReviewItem: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                itemId: components["parameters"]["ItemId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReviewRequest"];
            };
        };
        responses: {
            /** @description Graded result. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewResult"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            /** @description `attempt_out_of_step`: the attempt names a recorded one with the other verdict, or skips a number; `attempts` says how many are recorded. Nothing was recorded. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getFixIts: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Open fix-its, those waiting on the learner first, then the oldest. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FixItList"];
                };
            };
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    acknowledgeFixIt: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                itemId: components["parameters"]["ItemId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The fix-it after the acknowledgement. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FixIt"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getLearnerRecords: {
        parameters: {
            query?: {
                /** @description The `nextCursor` of the previous page. */
                cursor?: components["schemas"]["RecordsCursor"];
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The records. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LearnerRecords"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    getTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The caller's team and their own part in it. `team` is absent without one. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            401: components["responses"]["Unauthorized"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    createTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateTeamRequest"];
            };
        };
        responses: {
            /** @description The new team. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    previewTeamInvitation: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TeamInvitationToken"];
            };
        };
        responses: {
            /** @description The team the link leads to. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamInvitationPreview"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    joinTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["JoinTeamRequest"];
            };
        };
        responses: {
            /** @description The caller's team. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    leaveTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The caller has no team now. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    setTeamDisplayName: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TeamDisplayNameRequest"];
            };
        };
        responses: {
            /** @description The caller's team. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    renameTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenameTeamRequest"];
            };
        };
        responses: {
            /** @description The caller's team. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getTeamReport: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The report, as of now. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamReport"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    listTeamInvitations: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The seats and the links that have not expired or been withdrawn. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamInvitations"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
    createTeamInvitation: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateTeamInvitationRequest"];
            };
        };
        responses: {
            /** @description The link's token and what it allows. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamInvitationCreated"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    revokeTeamInvitation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                invitationId: components["parameters"]["InvitationId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The seats and the links left. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamInvitations"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    createTeamAssignment: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateTeamAssignmentRequest"];
            };
        };
        responses: {
            /** @description The report, with the new training in it. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamReport"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    endTeamAssignment: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                assignmentId: components["parameters"]["AssignmentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The report, without the training that was withdrawn. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamReport"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    removeTeamMember: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                memberId: components["parameters"]["MemberId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The report without them. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamReport"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    setTeamMemberRole: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                memberId: components["parameters"]["MemberId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SetTeamRoleRequest"];
            };
        };
        responses: {
            /** @description The report, with the new role in it. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamReport"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    transferTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TransferTeamRequest"];
            };
        };
        responses: {
            /** @description The caller's team. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    deleteTeam: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenameTeamRequest"];
            };
        };
        responses: {
            /** @description The caller has no team now. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyTeam"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            503: components["responses"]["ServiceUnavailable"];
            default: components["responses"]["Problem"];
        };
    };
    getTeamActivity: {
        parameters: {
            query?: {
                /** @description The `nextBefore` of the previous page. */
                before?: components["schemas"]["TeamActivityCursor"];
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description One page of at most 25 entries. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeamActivity"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["Problem"];
            429: components["responses"]["TooManyRequests"];
            default: components["responses"]["Problem"];
        };
    };
}
