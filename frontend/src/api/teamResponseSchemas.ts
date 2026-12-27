/**
 * Generated from api/openapi.yaml by `pnpm generate:api`.
 * Do not edit by hand: change the contract, then regenerate.
 */

import type { Schema } from './contract.ts'

/** The schema of each success response, by "method path status". */
export const RESPONSES: Readonly<Record<string, Schema>> = {
  "get /v1/team 200": {
    "$ref": "MyTeam"
  },
  "post /v1/team 201": {
    "$ref": "MyTeam"
  },
  "post /v1/team/invitation-preview 200": {
    "$ref": "TeamInvitationPreview"
  },
  "post /v1/team/join 200": {
    "$ref": "MyTeam"
  },
  "post /v1/team/leave 200": {
    "$ref": "MyTeam"
  },
  "post /v1/team/display-name 200": {
    "$ref": "MyTeam"
  },
  "post /v1/team/name 200": {
    "$ref": "MyTeam"
  },
  "get /v1/team/report 200": {
    "$ref": "TeamReport"
  },
  "get /v1/team/invitations 200": {
    "$ref": "TeamInvitations"
  },
  "post /v1/team/invitations 201": {
    "$ref": "TeamInvitationCreated"
  },
  "post /v1/team/invitations/{invitationId}/revocation 200": {
    "$ref": "TeamInvitations"
  },
  "post /v1/team/assignments 201": {
    "$ref": "TeamReport"
  },
  "post /v1/team/assignments/{assignmentId}/end 200": {
    "$ref": "TeamReport"
  },
  "post /v1/team/members/{memberId}/removal 200": {
    "$ref": "TeamReport"
  },
  "post /v1/team/members/{memberId}/role 200": {
    "$ref": "TeamReport"
  },
  "post /v1/team/transfer 200": {
    "$ref": "MyTeam"
  },
  "post /v1/team/deletion 200": {
    "$ref": "MyTeam"
  },
  "get /v1/team/activity 200": {
    "$ref": "TeamActivity"
  }
}

/** The component schemas those responses refer to, by name. */
export const SCHEMAS: Readonly<Record<string, Schema>> = {
  "MyTeam": {
    "type": "object",
    "properties": {
      "team": {
        "$ref": "TeamMembership"
      }
    }
  },
  "MyTraining": {
    "type": "object",
    "required": [
      "periodId",
      "rounds",
      "roundsDone",
      "repeat",
      "startsOn",
      "dueOn",
      "status"
    ],
    "properties": {
      "periodId": {
        "$ref": "TeamPeriodId"
      },
      "rounds": {
        "type": "integer",
        "minimum": 1
      },
      "roundsDone": {
        "type": "integer",
        "minimum": 0
      },
      "repeat": {
        "$ref": "TeamRepeat"
      },
      "startsOn": {
        "$ref": "TeamDate"
      },
      "dueOn": {
        "$ref": "TeamDate"
      },
      "status": {
        "$ref": "TeamTrainingStatus"
      },
      "completedOn": {
        "$ref": "TeamDate"
      }
    }
  },
  "TeamAccuracy": {
    "type": "object",
    "required": [
      "minimumPeople",
      "months"
    ],
    "properties": {
      "minimumPeople": {
        "type": "integer",
        "minimum": 2
      },
      "months": {
        "type": "array",
        "maxItems": 12,
        "items": {
          "$ref": "TeamAccuracyMonth"
        }
      }
    }
  },
  "TeamAccuracyMonth": {
    "type": "object",
    "required": [
      "month"
    ],
    "properties": {
      "month": {
        "type": "string",
        "pattern": "^[0-9]{4}-[0-9]{2}$"
      },
      "percent": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      }
    }
  },
  "TeamActivity": {
    "type": "object",
    "required": [
      "entries"
    ],
    "properties": {
      "entries": {
        "type": "array",
        "maxItems": 25,
        "items": {
          "$ref": "TeamActivityEntry"
        }
      },
      "nextBefore": {
        "$ref": "TeamActivityCursor"
      }
    }
  },
  "TeamActivityCursor": {
    "type": "string",
    "pattern": "^[0-9]{1,9}$"
  },
  "TeamActivityEntry": {
    "type": "object",
    "required": [
      "number",
      "kind",
      "at"
    ],
    "properties": {
      "number": {
        "type": "integer",
        "minimum": 1
      },
      "kind": {
        "$ref": "TeamActivityKind"
      },
      "at": {
        "type": "string"
      },
      "actor": {
        "$ref": "TeamName"
      },
      "subject": {
        "$ref": "TeamName"
      },
      "role": {
        "$ref": "TeamRole"
      },
      "rounds": {
        "type": "integer",
        "minimum": 1
      },
      "dueOn": {
        "$ref": "TeamDate"
      },
      "repeat": {
        "$ref": "TeamRepeat"
      },
      "maxUses": {
        "type": "integer",
        "minimum": 1
      }
    }
  },
  "TeamActivityKind": {
    "open": true,
    "type": "string",
    "pattern": "^[a-z][a-z0-9_]{0,63}$",
    "enum": [
      "team_created",
      "team_renamed",
      "invitation_created",
      "invitation_revoked",
      "member_joined",
      "member_renamed",
      "member_left",
      "member_removed",
      "role_changed",
      "ownership_transferred",
      "assignment_created",
      "assignment_ended"
    ]
  },
  "TeamDate": {
    "type": "string"
  },
  "TeamDisclosureVersion": {
    "type": "string",
    "enum": [
      "2026-12-27"
    ]
  },
  "TeamEntityId": {
    "type": "string",
    "pattern": "^[a-z0-9-]{8,64}$"
  },
  "TeamInvitation": {
    "type": "object",
    "required": [
      "id",
      "createdOn",
      "expiresAt",
      "maxUses",
      "uses"
    ],
    "properties": {
      "id": {
        "$ref": "TeamEntityId"
      },
      "label": {
        "$ref": "TeamName"
      },
      "createdOn": {
        "$ref": "TeamDate"
      },
      "expiresAt": {
        "type": "string"
      },
      "maxUses": {
        "type": "integer",
        "minimum": 1
      },
      "uses": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "TeamInvitationCreated": {
    "type": "object",
    "required": [
      "token",
      "invitation"
    ],
    "properties": {
      "token": {
        "$ref": "TeamInvitationSecret"
      },
      "invitation": {
        "$ref": "TeamInvitation"
      }
    }
  },
  "TeamInvitationPreview": {
    "type": "object",
    "required": [
      "name",
      "owner",
      "membership"
    ],
    "properties": {
      "name": {
        "$ref": "TeamName"
      },
      "owner": {
        "$ref": "TeamName"
      },
      "membership": {
        "type": "string",
        "enum": [
          "none",
          "this_team",
          "other_team"
        ]
      }
    }
  },
  "TeamInvitations": {
    "type": "object",
    "required": [
      "seats",
      "invitations"
    ],
    "properties": {
      "seats": {
        "$ref": "TeamSeats"
      },
      "invitations": {
        "type": "array",
        "items": {
          "$ref": "TeamInvitation"
        }
      }
    }
  },
  "TeamInvitationSecret": {
    "type": "string",
    "pattern": "^[A-Za-z0-9_-]{20,200}$"
  },
  "TeamManager": {
    "type": "object",
    "required": [
      "name",
      "role"
    ],
    "properties": {
      "name": {
        "$ref": "TeamName"
      },
      "role": {
        "$ref": "TeamRole"
      }
    }
  },
  "TeamMe": {
    "type": "object",
    "required": [
      "id",
      "name",
      "role",
      "joinedOn",
      "rounds",
      "disclosureVersion"
    ],
    "properties": {
      "id": {
        "$ref": "TeamEntityId"
      },
      "name": {
        "$ref": "TeamName"
      },
      "role": {
        "$ref": "TeamRole"
      },
      "joinedOn": {
        "$ref": "TeamDate"
      },
      "rounds": {
        "type": "integer",
        "minimum": 0
      },
      "lastActiveOn": {
        "$ref": "TeamDate"
      },
      "disclosureVersion": {
        "$ref": "TeamDisclosureVersion"
      }
    }
  },
  "TeamMemberRecord": {
    "type": "object",
    "required": [
      "id",
      "name",
      "role",
      "joinedOn",
      "rounds",
      "training"
    ],
    "properties": {
      "id": {
        "$ref": "TeamEntityId"
      },
      "name": {
        "$ref": "TeamName"
      },
      "role": {
        "$ref": "TeamRole"
      },
      "joinedOn": {
        "$ref": "TeamDate"
      },
      "rounds": {
        "type": "integer",
        "minimum": 0
      },
      "lastActiveOn": {
        "$ref": "TeamDate"
      },
      "training": {
        "type": "array",
        "items": {
          "$ref": "TeamTrainingRecord"
        }
      }
    }
  },
  "TeamMembership": {
    "type": "object",
    "required": [
      "name",
      "timeZone",
      "createdOn",
      "managers",
      "me",
      "training"
    ],
    "properties": {
      "name": {
        "$ref": "TeamName"
      },
      "timeZone": {
        "type": "string"
      },
      "createdOn": {
        "$ref": "TeamDate"
      },
      "managers": {
        "type": "array",
        "minItems": 1,
        "items": {
          "$ref": "TeamManager"
        }
      },
      "me": {
        "$ref": "TeamMe"
      },
      "training": {
        "type": "array",
        "items": {
          "$ref": "MyTraining"
        }
      }
    }
  },
  "TeamName": {
    "type": "string",
    "minLength": 1,
    "maxLength": 60
  },
  "TeamPeriodId": {
    "type": "string",
    "pattern": "^[a-z0-9-]{8,64}\\.[0-9]{1,4}$"
  },
  "TeamRepeat": {
    "type": "string",
    "enum": [
      "once",
      "monthly",
      "quarterly",
      "yearly"
    ]
  },
  "TeamReport": {
    "type": "object",
    "required": [
      "name",
      "timeZone",
      "generatedAt",
      "today",
      "since",
      "members",
      "training",
      "accuracy"
    ],
    "properties": {
      "name": {
        "$ref": "TeamName"
      },
      "timeZone": {
        "type": "string"
      },
      "generatedAt": {
        "type": "string"
      },
      "today": {
        "$ref": "TeamDate"
      },
      "since": {
        "$ref": "TeamDate"
      },
      "members": {
        "type": "array",
        "minItems": 1,
        "items": {
          "$ref": "TeamMemberRecord"
        }
      },
      "training": {
        "type": "array",
        "items": {
          "$ref": "TeamTrainingPeriod"
        }
      },
      "accuracy": {
        "$ref": "TeamAccuracy"
      }
    }
  },
  "TeamRole": {
    "type": "string",
    "enum": [
      "owner",
      "manager",
      "member"
    ]
  },
  "TeamSeats": {
    "type": "object",
    "required": [
      "used",
      "limit"
    ],
    "properties": {
      "used": {
        "type": "integer",
        "minimum": 1
      },
      "limit": {
        "type": "integer",
        "minimum": 1
      }
    }
  },
  "TeamTrainingPeriod": {
    "type": "object",
    "required": [
      "id",
      "assignmentId",
      "rounds",
      "repeat",
      "startsOn",
      "dueOn",
      "ended",
      "expected",
      "done"
    ],
    "properties": {
      "id": {
        "$ref": "TeamPeriodId"
      },
      "assignmentId": {
        "$ref": "TeamEntityId"
      },
      "rounds": {
        "type": "integer",
        "minimum": 1
      },
      "repeat": {
        "$ref": "TeamRepeat"
      },
      "startsOn": {
        "$ref": "TeamDate"
      },
      "dueOn": {
        "$ref": "TeamDate"
      },
      "ended": {
        "type": "boolean"
      },
      "expected": {
        "type": "integer",
        "minimum": 0
      },
      "done": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "TeamTrainingRecord": {
    "type": "object",
    "required": [
      "periodId",
      "status"
    ],
    "properties": {
      "periodId": {
        "$ref": "TeamPeriodId"
      },
      "status": {
        "$ref": "TeamTrainingStatus"
      },
      "completedOn": {
        "$ref": "TeamDate"
      }
    }
  },
  "TeamTrainingStatus": {
    "type": "string",
    "enum": [
      "done",
      "done_late",
      "to_do",
      "not_done",
      "not_expected"
    ]
  }
}
