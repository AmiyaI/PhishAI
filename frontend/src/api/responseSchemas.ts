/**
 * Generated from api/openapi.yaml by `pnpm generate:api`.
 * Do not edit by hand: change the contract, then regenerate.
 */

import type { Schema } from './contract.ts'

/** The schema of each success response, by "method path status". */
export const RESPONSES: Readonly<Record<string, Schema>> = {
  "get /v1/demo/scenarios 200": {
    "type": "object",
    "required": [
      "scenarios"
    ],
    "properties": {
      "scenarios": {
        "type": "array",
        "items": {
          "$ref": "Scenario"
        }
      }
    }
  },
  "post /v1/demo/scenarios/{scenarioId}/attempts 200": {
    "$ref": "AttemptResult"
  },
  "post /v1/waitlist 202": {
    "$ref": "WaitlistReceipt"
  },
  "post /v1/scenarios 201": {
    "$ref": "Scenario"
  },
  "post /v1/scenarios/{scenarioId}/attempts 200": {
    "$ref": "AttemptResult"
  },
  "post /v1/scenarios/{scenarioId}/audio 200": {
    "type": "object",
    "required": [
      "url",
      "expiresInSeconds"
    ],
    "properties": {
      "url": {
        "type": "string"
      },
      "expiresInSeconds": {
        "type": "integer"
      }
    }
  },
  "get /v1/me/progress 200": {
    "$ref": "Progress"
  },
  "post /v1/analyses 200": {
    "$ref": "Analysis"
  },
  "post /v1/rounds 200": {
    "$ref": "RoundStart"
  },
  "post /v1/rounds 201": {
    "$ref": "RoundStart"
  },
  "get /v1/rounds/current 200": {
    "$ref": "Round"
  },
  "post /v1/rounds/{roundId}/items/{itemId}/answer 200": {
    "$ref": "RoundAnswerResult"
  },
  "post /v1/rounds/{roundId}/items/{itemId}/correction 200": {
    "$ref": "CorrectionResult"
  },
  "post /v1/rounds/{roundId}/completion 200": {
    "$ref": "RoundSummary"
  },
  "post /v1/practice-pool/items 201": {
    "$ref": "PoolFillResult"
  },
  "post /v1/practice-pool/items/{itemId}/audio 200": {
    "type": "object",
    "required": [
      "url",
      "expiresInSeconds"
    ],
    "properties": {
      "url": {
        "type": "string"
      },
      "expiresInSeconds": {
        "type": "integer"
      }
    }
  },
  "get /v1/me/progression 200": {
    "$ref": "Progression"
  },
  "get /v1/me/reviews 200": {
    "type": "object",
    "required": [
      "items"
    ],
    "properties": {
      "items": {
        "type": "array",
        "maxItems": 10,
        "items": {
          "$ref": "ReviewItem"
        }
      }
    }
  },
  "post /v1/me/reviews/{itemId}/answer 200": {
    "$ref": "ReviewResult"
  },
  "get /v1/me/fix-its 200": {
    "$ref": "FixItList"
  },
  "post /v1/me/fix-its/{itemId}/acknowledgement 200": {
    "$ref": "FixIt"
  },
  "get /v1/me/records 200": {
    "$ref": "LearnerRecords"
  },
  "get /v1/orgs 200": {
    "$ref": "OrgList"
  },
  "post /v1/orgs 201": {
    "$ref": "OrgDetail"
  },
  "post /v1/orgs/join 200": {
    "$ref": "OrgSummary"
  },
  "get /v1/orgs/{orgId} 200": {
    "$ref": "OrgDetail"
  },
  "post /v1/orgs/{orgId}/invites 201": {
    "$ref": "OrgInvite"
  },
  "get /v1/orgs/{orgId}/members 200": {
    "$ref": "OrgMemberList"
  },
  "post /v1/orgs/{orgId}/members/{userId}/remove 200": {
    "$ref": "OrgDetail"
  },
  "get /v1/orgs/{orgId}/compliance-report 200": {
    "$ref": "ComplianceReport"
  },
  "post /v1/orgs/{orgId}/brand-watch/domains 201": {
    "$ref": "BrandWatchOverview"
  },
  "get /v1/orgs/{orgId}/brand-watch/alerts 200": {
    "$ref": "BrandWatchOverview"
  },
  "post /v1/orgs/{orgId}/brand-watch/scan 200": {
    "$ref": "BrandWatchOverview"
  },
  "get /v1/certificates 200": {
    "$ref": "CertificateList"
  },
  "post /v1/certificates 200": {
    "$ref": "Certificate"
  },
  "post /v1/certificates 201": {
    "$ref": "Certificate"
  },
  "get /v1/certificates/verify/{certificateId} 200": {
    "$ref": "CertificateVerification"
  },
  "post /v1/billing/checkout-session 200": {
    "$ref": "CheckoutSession"
  },
  "post /v1/billing/portal-session 200": {
    "$ref": "PortalSession"
  },
  "post /v1/billing/webhook 200": {
    "$ref": "WebhookReceipt"
  }
}

/** The component schemas those responses refer to, by name. */
export const SCHEMAS: Readonly<Record<string, Schema>> = {
  "Achievement": {
    "type": "object",
    "required": [
      "id",
      "name",
      "criterion",
      "earned"
    ],
    "properties": {
      "id": {
        "$ref": "AchievementId"
      },
      "name": {
        "type": "string"
      },
      "criterion": {
        "type": "string"
      },
      "earned": {
        "type": "boolean"
      }
    }
  },
  "AchievementId": {
    "type": "string",
    "enum": [
      "first_catch",
      "clean_round",
      "steady",
      "week",
      "month",
      "level_head",
      "no_overreach",
      "triple_channel",
      "domain_eye",
      "cool_under_pressure",
      "credential_guard",
      "sender_check",
      "comeback",
      "reporter",
      "certificate_earned"
    ]
  },
  "Analysis": {
    "type": "object",
    "required": [
      "verdict",
      "confidence",
      "summary",
      "indicators",
      "recommendedActions"
    ],
    "properties": {
      "verdict": {
        "type": "string",
        "enum": [
          "likely_phishing",
          "suspicious",
          "likely_legitimate"
        ]
      },
      "confidence": {
        "type": "string",
        "enum": [
          "low",
          "medium",
          "high"
        ]
      },
      "summary": {
        "type": "string"
      },
      "indicators": {
        "type": "array",
        "items": {
          "type": "object",
          "required": [
            "category",
            "evidence",
            "severity"
          ],
          "properties": {
            "category": {
              "$ref": "IndicatorCategory"
            },
            "evidence": {
              "type": "string"
            },
            "severity": {
              "type": "string",
              "enum": [
                "low",
                "medium",
                "high"
              ]
            }
          }
        }
      },
      "recommendedActions": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "progression": {
        "type": "object",
        "required": [
          "xpAwarded",
          "achievementsEarned",
          "level",
          "levelsGained"
        ],
        "properties": {
          "xpAwarded": {
            "type": "integer",
            "minimum": 0
          },
          "achievementsEarned": {
            "type": "array",
            "items": {
              "$ref": "Achievement"
            }
          },
          "level": {
            "$ref": "LevelProgress"
          },
          "levelsGained": {
            "$ref": "LevelsGained"
          }
        }
      }
    }
  },
  "AnswerPhase": {
    "open": true,
    "type": "string",
    "enum": [
      "first",
      "correction",
      "unanswered",
      "review"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "AnswerRecord": {
    "type": "object",
    "required": [
      "seq",
      "itemId",
      "templateId",
      "module",
      "kind",
      "tier",
      "phase",
      "correct",
      "new",
      "counted",
      "at",
      "rulesVersion"
    ],
    "properties": {
      "seq": {
        "type": "integer",
        "minimum": 0
      },
      "roundId": {
        "$ref": "RoundId"
      },
      "itemId": {
        "$ref": "ScenarioId"
      },
      "templateId": {
        "type": "string"
      },
      "module": {
        "$ref": "ScenarioType"
      },
      "kind": {
        "$ref": "Verdict"
      },
      "tier": {
        "type": "integer",
        "minimum": 1,
        "maximum": 3
      },
      "phase": {
        "$ref": "AnswerPhase"
      },
      "verdict": {
        "$ref": "Verdict"
      },
      "correct": {
        "type": "boolean"
      },
      "new": {
        "type": "boolean"
      },
      "counted": {
        "type": "boolean"
      },
      "attempt": {
        "type": "integer",
        "minimum": 1
      },
      "fixItId": {
        "$ref": "ScenarioId"
      },
      "at": {
        "type": "string"
      },
      "seconds": {
        "type": "number",
        "minimum": 0
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      },
      "revisit": {
        "$ref": "Revisit"
      }
    }
  },
  "AttemptResult": {
    "type": "object",
    "required": [
      "verdict",
      "correct",
      "answer",
      "redFlags",
      "explanation"
    ],
    "properties": {
      "verdict": {
        "$ref": "Verdict"
      },
      "correct": {
        "type": "boolean"
      },
      "answer": {
        "$ref": "Verdict"
      },
      "redFlags": {
        "type": "array",
        "items": {
          "$ref": "RedFlag"
        }
      },
      "explanation": {
        "type": "string"
      }
    }
  },
  "BrandWatchAlert": {
    "type": "object",
    "required": [
      "id",
      "monitoredDomain",
      "candidateDomain",
      "reason",
      "matchKind",
      "detectedAt",
      "note"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "monitoredDomain": {
        "type": "string"
      },
      "candidateDomain": {
        "type": "string"
      },
      "reason": {
        "type": "string"
      },
      "matchKind": {
        "type": "string",
        "enum": [
          "combo",
          "subdomain",
          "homoglyph",
          "digits",
          "other_suffix"
        ]
      },
      "detectedAt": {
        "type": "string"
      },
      "note": {
        "type": "string"
      }
    }
  },
  "BrandWatchOverview": {
    "type": "object",
    "required": [
      "orgId",
      "plan",
      "enabled",
      "domains",
      "alerts",
      "statement"
    ],
    "properties": {
      "orgId": {
        "$ref": "ScenarioId"
      },
      "plan": {
        "$ref": "PlanTier"
      },
      "enabled": {
        "type": "boolean"
      },
      "domains": {
        "type": "array",
        "maxItems": 5,
        "items": {
          "type": "string"
        }
      },
      "alerts": {
        "type": "array",
        "maxItems": 50,
        "items": {
          "$ref": "BrandWatchAlert"
        }
      },
      "lastScanAt": {
        "type": "string"
      },
      "statement": {
        "type": "string"
      }
    }
  },
  "Calibration": {
    "type": "object",
    "required": [
      "hits",
      "misses",
      "falseAlarms",
      "correctRejections"
    ],
    "properties": {
      "hits": {
        "type": "integer",
        "minimum": 0
      },
      "misses": {
        "type": "integer",
        "minimum": 0
      },
      "falseAlarms": {
        "type": "integer",
        "minimum": 0
      },
      "correctRejections": {
        "type": "integer",
        "minimum": 0
      },
      "hitRate": {
        "type": "number",
        "minimum": 0,
        "maximum": 1
      },
      "falseAlarmRate": {
        "type": "number",
        "minimum": 0,
        "maximum": 1
      },
      "bias": {
        "type": "string",
        "enum": [
          "cautious",
          "balanced",
          "trusting"
        ]
      }
    }
  },
  "CapReason": {
    "open": true,
    "type": "string",
    "enum": [
      "record_not_full",
      "recent_mistakes",
      "harder_items_needed",
      "new_answers_needed",
      "open_fix_its",
      "history_below_bar",
      "answers_pending"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "Certificate": {
    "type": "object",
    "required": [
      "certificateId",
      "issuedAt",
      "expiresAt",
      "status",
      "passMark",
      "rulesVersion",
      "modules",
      "statement"
    ],
    "properties": {
      "certificateId": {
        "$ref": "ScenarioId"
      },
      "recipientLabel": {
        "type": "string",
        "minLength": 1,
        "maxLength": 80
      },
      "issuedAt": {
        "type": "string"
      },
      "expiresAt": {
        "type": "string"
      },
      "status": {
        "$ref": "CertificateStatus"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      },
      "modules": {
        "type": "array",
        "maxItems": 3,
        "items": {
          "$ref": "CertificateModuleScore"
        }
      },
      "statement": {
        "type": "string"
      }
    }
  },
  "CertificateList": {
    "type": "object",
    "required": [
      "certificates"
    ],
    "properties": {
      "certificates": {
        "type": "array",
        "maxItems": 50,
        "items": {
          "$ref": "Certificate"
        }
      }
    }
  },
  "CertificateModuleScore": {
    "type": "object",
    "required": [
      "module",
      "name",
      "score",
      "status"
    ],
    "properties": {
      "module": {
        "$ref": "ScenarioType"
      },
      "name": {
        "type": "string"
      },
      "score": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "status": {
        "$ref": "ModuleStatus"
      }
    }
  },
  "CertificateStatus": {
    "type": "string",
    "enum": [
      "active",
      "expired"
    ]
  },
  "CertificateVerification": {
    "type": "object",
    "required": [
      "certificateId",
      "valid",
      "status",
      "issuedAt",
      "expiresAt",
      "passMark",
      "rulesVersion",
      "modules",
      "statement"
    ],
    "properties": {
      "certificateId": {
        "$ref": "ScenarioId"
      },
      "valid": {
        "type": "boolean"
      },
      "status": {
        "$ref": "CertificateStatus"
      },
      "issuedAt": {
        "type": "string"
      },
      "expiresAt": {
        "type": "string"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      },
      "modules": {
        "type": "array",
        "maxItems": 3,
        "items": {
          "$ref": "CertificateModuleScore"
        }
      },
      "statement": {
        "type": "string"
      }
    }
  },
  "ChannelAccuracy": {
    "type": "object",
    "required": [
      "answered",
      "correct"
    ],
    "properties": {
      "answered": {
        "type": "integer",
        "minimum": 0
      },
      "correct": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "CheckoutSession": {
    "type": "object",
    "required": [
      "sessionId",
      "url"
    ],
    "properties": {
      "sessionId": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      },
      "url": {
        "type": "string"
      }
    }
  },
  "ComplianceReport": {
    "type": "object",
    "required": [
      "orgId",
      "orgName",
      "generatedAt",
      "statement",
      "seatLimit",
      "memberCount",
      "certificateCount",
      "passMark",
      "members"
    ],
    "properties": {
      "orgId": {
        "$ref": "ScenarioId"
      },
      "orgName": {
        "type": "string",
        "minLength": 1,
        "maxLength": 80
      },
      "generatedAt": {
        "type": "string"
      },
      "statement": {
        "type": "string"
      },
      "seatLimit": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "memberCount": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "certificateCount": {
        "type": "integer",
        "minimum": 0,
        "maximum": 10000
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "members": {
        "type": "array",
        "maxItems": 10000,
        "items": {
          "$ref": "OrgMemberView"
        }
      }
    }
  },
  "CorrectionResult": {
    "type": "object",
    "required": [
      "verdict",
      "correct",
      "answer",
      "redFlags",
      "explanation",
      "attempt",
      "xpAwarded",
      "corrections"
    ],
    "properties": {
      "verdict": {
        "$ref": "Verdict"
      },
      "correct": {
        "type": "boolean"
      },
      "answer": {
        "$ref": "Verdict"
      },
      "redFlags": {
        "type": "array",
        "items": {
          "$ref": "RedFlag"
        }
      },
      "explanation": {
        "type": "string"
      },
      "attempt": {
        "type": "integer",
        "minimum": 1
      },
      "xpAwarded": {
        "type": "integer",
        "minimum": 0,
        "maximum": 0
      },
      "corrections": {
        "$ref": "RoundCorrections"
      }
    }
  },
  "Difficulty": {
    "type": "integer",
    "minimum": 1,
    "maximum": 5
  },
  "EmailContent": {
    "type": "object",
    "required": [
      "fromName",
      "fromAddress",
      "subject",
      "body"
    ],
    "properties": {
      "fromName": {
        "type": "string"
      },
      "fromAddress": {
        "type": "string"
      },
      "subject": {
        "type": "string"
      },
      "body": {
        "type": "string"
      },
      "linkText": {
        "type": "string"
      },
      "linkUrl": {
        "type": "string"
      }
    }
  },
  "EmailScenario": {
    "type": "object",
    "required": [
      "id",
      "type",
      "organization",
      "content"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "type": {
        "const": "email"
      },
      "difficulty": {
        "$ref": "Difficulty"
      },
      "organization": {
        "$ref": "Organization"
      },
      "content": {
        "$ref": "EmailContent"
      }
    }
  },
  "FixIt": {
    "type": "object",
    "required": [
      "id",
      "module",
      "kind",
      "cause",
      "openedAt",
      "state",
      "failedAttempts",
      "scenario",
      "answer",
      "redFlags",
      "explanation"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "module": {
        "$ref": "ScenarioType"
      },
      "kind": {
        "$ref": "Verdict"
      },
      "category": {
        "$ref": "IndicatorCategory"
      },
      "cause": {
        "$ref": "FixItCause"
      },
      "verdict": {
        "$ref": "Verdict"
      },
      "roundId": {
        "$ref": "RoundId"
      },
      "openedAt": {
        "type": "string"
      },
      "seenAt": {
        "type": "string"
      },
      "state": {
        "$ref": "FixItState"
      },
      "failedAttempts": {
        "type": "integer",
        "minimum": 0
      },
      "scenario": {
        "$ref": "Scenario"
      },
      "answer": {
        "$ref": "Verdict"
      },
      "redFlags": {
        "type": "array",
        "items": {
          "$ref": "RedFlag"
        }
      },
      "explanation": {
        "type": "string"
      }
    }
  },
  "FixItCause": {
    "open": true,
    "type": "string",
    "enum": [
      "wrong",
      "unanswered",
      "review"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "FixItList": {
    "type": "object",
    "required": [
      "items",
      "total"
    ],
    "properties": {
      "items": {
        "type": "array",
        "maxItems": 10,
        "items": {
          "$ref": "FixIt"
        }
      },
      "total": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "FixItState": {
    "open": true,
    "type": "string",
    "enum": [
      "see_why",
      "waiting",
      "ready",
      "waiting_for_content"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "IndicatorCategory": {
    "open": true,
    "type": "string",
    "pattern": "^[a-z][a-z0-9_]{0,63}$",
    "enum": [
      "lookalike_domain",
      "suspicious_link",
      "urgency_or_threat",
      "credential_request",
      "payment_or_gift_card_request",
      "sender_mismatch",
      "impersonation",
      "unexpected_attachment",
      "too_good_to_be_true",
      "poor_grammar_or_formatting",
      "code_request",
      "money_transfer_request",
      "remote_access_request",
      "personal_information_request",
      "callback_request",
      "secrecy_request"
    ]
  },
  "ItemCorrection": {
    "type": "object",
    "required": [
      "status",
      "attempts"
    ],
    "properties": {
      "status": {
        "type": "string",
        "enum": [
          "pending",
          "corrected"
        ]
      },
      "attempts": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "LearnerRecords": {
    "type": "object",
    "required": [
      "formatVersion",
      "generatedAt",
      "statement",
      "passMark",
      "rulesVersion",
      "modules",
      "answers",
      "moduleEvents"
    ],
    "properties": {
      "formatVersion": {
        "type": "integer",
        "enum": [
          1
        ]
      },
      "generatedAt": {
        "type": "string"
      },
      "statement": {
        "type": "string"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      },
      "modules": {
        "type": "array",
        "items": {
          "$ref": "ModuleRecordExport"
        }
      },
      "answers": {
        "type": "array",
        "maxItems": 200,
        "items": {
          "$ref": "AnswerRecord"
        }
      },
      "moduleEvents": {
        "type": "array",
        "maxItems": 200,
        "items": {
          "$ref": "ModuleEventRecord"
        }
      },
      "nextCursor": {
        "$ref": "RecordsCursor"
      }
    }
  },
  "LevelProgress": {
    "type": "object",
    "required": [
      "level",
      "title",
      "totalXp",
      "xpIntoLevel",
      "fraction"
    ],
    "properties": {
      "level": {
        "type": "integer",
        "minimum": 1,
        "maximum": 20
      },
      "title": {
        "type": "string"
      },
      "totalXp": {
        "type": "integer",
        "minimum": 0
      },
      "xpIntoLevel": {
        "type": "integer",
        "minimum": 0
      },
      "xpForNextLevel": {
        "type": "integer",
        "minimum": 1
      },
      "xpToNextLevel": {
        "type": "integer",
        "minimum": 1
      },
      "fraction": {
        "type": "number",
        "minimum": 0,
        "maximum": 1
      }
    }
  },
  "LevelsGained": {
    "type": "array",
    "items": {
      "type": "integer",
      "minimum": 2,
      "maximum": 20
    }
  },
  "MemberModuleScore": {
    "type": "object",
    "required": [
      "module",
      "status",
      "passMark"
    ],
    "properties": {
      "module": {
        "$ref": "ScenarioType"
      },
      "score": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "status": {
        "$ref": "ModuleStatus"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      }
    }
  },
  "ModuleChange": {
    "type": "object",
    "required": [
      "module",
      "statusBefore",
      "statusAfter",
      "counted",
      "fixItOpened",
      "fixItCleared"
    ],
    "properties": {
      "module": {
        "$ref": "ScenarioType"
      },
      "scoreBefore": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "scoreAfter": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "statusBefore": {
        "$ref": "ModuleStatus"
      },
      "statusAfter": {
        "$ref": "ModuleStatus"
      },
      "counted": {
        "type": "boolean"
      },
      "fixItOpened": {
        "type": "boolean"
      },
      "fixItCleared": {
        "type": "boolean"
      }
    }
  },
  "ModuleEventKind": {
    "open": true,
    "type": "string",
    "enum": [
      "status_changed",
      "fix_it_opened",
      "fix_it_seen",
      "fix_it_failed",
      "fix_it_cleared"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "ModuleEventRecord": {
    "type": "object",
    "required": [
      "seq",
      "kind",
      "module",
      "at",
      "status",
      "passMark",
      "rulesVersion"
    ],
    "properties": {
      "seq": {
        "type": "integer",
        "minimum": 0
      },
      "kind": {
        "$ref": "ModuleEventKind"
      },
      "module": {
        "$ref": "ScenarioType"
      },
      "at": {
        "type": "string"
      },
      "score": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "status": {
        "$ref": "ModuleStatus"
      },
      "previousStatus": {
        "$ref": "ModuleStatus"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      },
      "roundId": {
        "$ref": "RoundId"
      },
      "itemId": {
        "$ref": "ScenarioId"
      },
      "fixItId": {
        "$ref": "ScenarioId"
      },
      "contrastItemId": {
        "$ref": "ScenarioId"
      }
    }
  },
  "ModuleRecordExport": {
    "type": "object",
    "required": [
      "module",
      "name",
      "status",
      "passMark",
      "mastered",
      "lms"
    ],
    "properties": {
      "module": {
        "$ref": "ScenarioType"
      },
      "name": {
        "type": "string"
      },
      "score": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "status": {
        "$ref": "ModuleStatus"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "mastered": {
        "type": "boolean"
      },
      "firstProficientAt": {
        "type": "string"
      },
      "masteredAt": {
        "type": "string"
      },
      "lastEvidenceAt": {
        "type": "string"
      },
      "lms": {
        "type": "object",
        "required": [
          "scoreMin",
          "scoreMax",
          "scaledPassingScore",
          "successStatus",
          "completionStatus"
        ],
        "properties": {
          "scoreRaw": {
            "type": "integer",
            "minimum": 0,
            "maximum": 100
          },
          "scoreMin": {
            "type": "integer",
            "enum": [
              0
            ]
          },
          "scoreMax": {
            "type": "integer",
            "enum": [
              100
            ]
          },
          "scoreScaled": {
            "type": "number",
            "minimum": 0,
            "maximum": 1
          },
          "scaledPassingScore": {
            "type": "number",
            "minimum": 0,
            "maximum": 1
          },
          "successStatus": {
            "type": "string",
            "enum": [
              "passed",
              "failed",
              "unknown"
            ]
          },
          "completionStatus": {
            "type": "string",
            "enum": [
              "completed",
              "incomplete"
            ]
          }
        }
      }
    }
  },
  "ModuleScore": {
    "type": "object",
    "required": [
      "module",
      "name",
      "status",
      "passMark",
      "answersToShow",
      "record",
      "history",
      "historyBarMet",
      "capped",
      "capReasons",
      "missing",
      "openFixIts",
      "rulesVersion"
    ],
    "properties": {
      "module": {
        "$ref": "ScenarioType"
      },
      "name": {
        "type": "string"
      },
      "score": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      },
      "status": {
        "$ref": "ModuleStatus"
      },
      "passMark": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "answersToShow": {
        "type": "integer",
        "minimum": 0,
        "maximum": 8
      },
      "record": {
        "type": "object",
        "required": [
          "phishing",
          "genuine"
        ],
        "properties": {
          "phishing": {
            "type": "array",
            "maxItems": 8,
            "items": {
              "$ref": "RecordAnswer"
            }
          },
          "genuine": {
            "type": "array",
            "maxItems": 8,
            "items": {
              "$ref": "RecordAnswer"
            }
          }
        }
      },
      "history": {
        "type": "object",
        "required": [
          "phishingAnswered",
          "phishingCaught",
          "genuineAnswered",
          "genuineFlagged"
        ],
        "properties": {
          "phishingAnswered": {
            "type": "integer",
            "minimum": 0
          },
          "phishingCaught": {
            "type": "integer",
            "minimum": 0
          },
          "genuineAnswered": {
            "type": "integer",
            "minimum": 0
          },
          "genuineFlagged": {
            "type": "integer",
            "minimum": 0
          }
        }
      },
      "historyBarMet": {
        "type": "boolean"
      },
      "capped": {
        "type": "boolean"
      },
      "capReasons": {
        "type": "array",
        "items": {
          "$ref": "CapReason"
        }
      },
      "missing": {
        "type": "object",
        "required": [
          "phishingAnswers",
          "genuineAnswers",
          "phishingMistakes",
          "genuineMistakes",
          "harderPhishing",
          "harderGenuine"
        ],
        "properties": {
          "phishingAnswers": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          },
          "genuineAnswers": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          },
          "phishingMistakes": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          },
          "genuineMistakes": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          },
          "harderPhishing": {
            "type": "integer",
            "minimum": 0,
            "maximum": 2
          },
          "harderGenuine": {
            "type": "integer",
            "minimum": 0,
            "maximum": 2
          },
          "newPhishing": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          },
          "newGenuine": {
            "type": "integer",
            "minimum": 0,
            "maximum": 8
          }
        }
      },
      "openFixIts": {
        "type": "integer",
        "minimum": 0
      },
      "firstProficientAt": {
        "type": "string"
      },
      "masteredAt": {
        "type": "string"
      },
      "lastEvidenceAt": {
        "type": "string"
      },
      "rulesVersion": {
        "type": "integer",
        "minimum": 1
      }
    }
  },
  "ModuleStatus": {
    "open": true,
    "type": "string",
    "enum": [
      "not_shown",
      "in_progress",
      "proficient",
      "mastered"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "OpenRound": {
    "type": "object",
    "required": [
      "id",
      "status",
      "openedAt",
      "expiresAt",
      "itemCount",
      "answered"
    ],
    "properties": {
      "id": {
        "$ref": "RoundId"
      },
      "status": {
        "type": "string",
        "enum": [
          "open",
          "expired"
        ]
      },
      "openedAt": {
        "type": "string"
      },
      "expiresAt": {
        "type": "string"
      },
      "itemCount": {
        "type": "integer",
        "minimum": 1,
        "maximum": 8
      },
      "answered": {
        "type": "integer",
        "minimum": 0,
        "maximum": 8
      },
      "corrections": {
        "$ref": "RoundCorrections"
      },
      "kind": {
        "$ref": "RoundKind"
      }
    }
  },
  "Organization": {
    "type": "object",
    "required": [
      "id",
      "name",
      "logo",
      "color"
    ],
    "properties": {
      "id": {
        "type": "string",
        "pattern": "^[a-z0-9]+$"
      },
      "name": {
        "type": "string",
        "minLength": 1
      },
      "logo": {
        "type": [
          "string",
          "null"
        ],
        "pattern": "^[a-z0-9]+$"
      },
      "color": {
        "type": "string",
        "pattern": "^#[0-9A-F]{6}$"
      }
    }
  },
  "OrgDetail": {
    "type": "object",
    "required": [
      "id",
      "name",
      "plan",
      "seatLimit",
      "memberCount",
      "role",
      "ownerId",
      "subscriptionStatus",
      "billingEnabled",
      "brandWatchEnabled",
      "brandWatchDomainsCount",
      "createdAt"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "name": {
        "type": "string",
        "minLength": 1,
        "maxLength": 80
      },
      "plan": {
        "$ref": "PlanTier"
      },
      "seatLimit": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "memberCount": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "role": {
        "$ref": "OrgRole"
      },
      "ownerId": {
        "type": "string",
        "pattern": "^[A-Za-z0-9_-]{1,128}$"
      },
      "subscriptionStatus": {
        "$ref": "SubscriptionStatus"
      },
      "billingEnabled": {
        "type": "boolean"
      },
      "brandWatchEnabled": {
        "type": "boolean"
      },
      "brandWatchDomainsCount": {
        "type": "integer",
        "minimum": 0,
        "maximum": 5
      },
      "createdAt": {
        "type": "string"
      }
    }
  },
  "OrgInvite": {
    "type": "object",
    "required": [
      "code",
      "invitePath",
      "expiresAt",
      "maxUses",
      "usedCount"
    ],
    "properties": {
      "code": {
        "type": "string",
        "minLength": 16,
        "maxLength": 128
      },
      "invitePath": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      },
      "expiresAt": {
        "type": "string"
      },
      "maxUses": {
        "type": "integer",
        "minimum": 1,
        "maximum": 100
      },
      "usedCount": {
        "type": "integer",
        "minimum": 0,
        "maximum": 100
      }
    }
  },
  "OrgList": {
    "type": "object",
    "required": [
      "orgs"
    ],
    "properties": {
      "orgs": {
        "type": "array",
        "maxItems": 20,
        "items": {
          "$ref": "OrgSummary"
        }
      }
    }
  },
  "OrgMemberList": {
    "type": "object",
    "required": [
      "orgId",
      "seatLimit",
      "memberCount",
      "members"
    ],
    "properties": {
      "orgId": {
        "$ref": "ScenarioId"
      },
      "seatLimit": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "memberCount": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "members": {
        "type": "array",
        "maxItems": 10000,
        "items": {
          "$ref": "OrgMemberView"
        }
      }
    }
  },
  "OrgMemberView": {
    "type": "object",
    "required": [
      "userId",
      "displayLabel",
      "role",
      "joinedAt",
      "proficientModules",
      "requiredModules",
      "certificateActive",
      "modules"
    ],
    "properties": {
      "userId": {
        "type": "string",
        "pattern": "^[A-Za-z0-9_-]{1,128}$"
      },
      "displayLabel": {
        "type": "string",
        "minLength": 1,
        "maxLength": 64
      },
      "role": {
        "$ref": "OrgRole"
      },
      "joinedAt": {
        "type": "string"
      },
      "proficientModules": {
        "type": "integer",
        "minimum": 0,
        "maximum": 3
      },
      "requiredModules": {
        "type": "integer",
        "minimum": 3,
        "maximum": 3
      },
      "certificateActive": {
        "type": "boolean"
      },
      "certificateExpiresAt": {
        "type": "string"
      },
      "modules": {
        "type": "array",
        "maxItems": 3,
        "items": {
          "$ref": "MemberModuleScore"
        }
      }
    }
  },
  "OrgRole": {
    "type": "string",
    "enum": [
      "owner",
      "admin",
      "member"
    ]
  },
  "OrgSummary": {
    "type": "object",
    "required": [
      "id",
      "name",
      "plan",
      "seatLimit",
      "memberCount",
      "role",
      "createdAt"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "name": {
        "type": "string",
        "minLength": 1,
        "maxLength": 80
      },
      "plan": {
        "$ref": "PlanTier"
      },
      "seatLimit": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "memberCount": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10000
      },
      "role": {
        "$ref": "OrgRole"
      },
      "createdAt": {
        "type": "string"
      }
    }
  },
  "PlanTier": {
    "type": "string",
    "enum": [
      "free",
      "pro",
      "team",
      "business"
    ]
  },
  "PoolFillResult": {
    "type": "object",
    "required": [
      "itemsNeeded"
    ],
    "properties": {
      "itemsNeeded": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "PortalSession": {
    "type": "object",
    "required": [
      "url"
    ],
    "properties": {
      "url": {
        "type": "string"
      }
    }
  },
  "Practice": {
    "type": "object",
    "required": [
      "status",
      "itemsNeeded",
      "fillsAvailable",
      "freshRoundsLeft"
    ],
    "properties": {
      "status": {
        "type": "string",
        "enum": [
          "ready",
          "preparing",
          "out_of_practice"
        ]
      },
      "itemsNeeded": {
        "type": "integer",
        "minimum": 0
      },
      "fillsAvailable": {
        "type": "integer",
        "minimum": 0
      },
      "freshRoundsLeft": {
        "type": "integer",
        "minimum": 0
      },
      "fixItChecksReady": {
        "type": "integer",
        "minimum": 0
      },
      "nextRevisitAt": {
        "type": "string"
      }
    }
  },
  "Progress": {
    "type": "object",
    "required": [
      "totalAttempts",
      "correctAttempts",
      "currentStreak",
      "byType",
      "weakestIndicators",
      "recent"
    ],
    "properties": {
      "totalAttempts": {
        "type": "integer",
        "minimum": 0
      },
      "correctAttempts": {
        "type": "integer",
        "minimum": 0
      },
      "currentStreak": {
        "type": "integer",
        "minimum": 0
      },
      "byType": {
        "type": "object",
        "required": [
          "email",
          "voice",
          "web"
        ],
        "properties": {
          "email": {
            "$ref": "TypeStats"
          },
          "voice": {
            "$ref": "TypeStats"
          },
          "web": {
            "$ref": "TypeStats"
          }
        }
      },
      "weakestIndicators": {
        "type": "array",
        "items": {
          "type": "object",
          "required": [
            "category",
            "missed",
            "seen"
          ],
          "properties": {
            "category": {
              "$ref": "IndicatorCategory"
            },
            "missed": {
              "type": "integer",
              "minimum": 0
            },
            "seen": {
              "type": "integer",
              "minimum": 0
            }
          }
        }
      },
      "recent": {
        "type": "array",
        "maxItems": 20,
        "items": {
          "type": "object",
          "required": [
            "scenarioId",
            "type",
            "correct",
            "attemptedAt"
          ],
          "properties": {
            "scenarioId": {
              "$ref": "ScenarioId"
            },
            "type": {
              "$ref": "ScenarioType"
            },
            "correct": {
              "type": "boolean"
            },
            "attemptedAt": {
              "type": "string"
            }
          }
        }
      }
    }
  },
  "Progression": {
    "type": "object",
    "required": [
      "totalXp",
      "level",
      "streak",
      "achievements",
      "byChannel",
      "byCategory",
      "calibration",
      "today",
      "timeZone",
      "practice",
      "modules",
      "fixIts"
    ],
    "properties": {
      "totalXp": {
        "type": "integer",
        "minimum": 0
      },
      "modules": {
        "type": "array",
        "items": {
          "$ref": "ModuleScore"
        }
      },
      "fixIts": {
        "type": "object",
        "required": [
          "open",
          "seeWhy",
          "ready"
        ],
        "properties": {
          "open": {
            "type": "integer",
            "minimum": 0
          },
          "seeWhy": {
            "type": "integer",
            "minimum": 0
          },
          "ready": {
            "type": "integer",
            "minimum": 0
          }
        }
      },
      "level": {
        "$ref": "LevelProgress"
      },
      "practice": {
        "$ref": "Practice"
      },
      "openRound": {
        "$ref": "OpenRound"
      },
      "streak": {
        "type": "object",
        "required": [
          "days",
          "longest",
          "status",
          "freezeAvailableThisWeek"
        ],
        "properties": {
          "days": {
            "type": "integer",
            "minimum": 0
          },
          "longest": {
            "type": "integer",
            "minimum": 0
          },
          "status": {
            "type": "string",
            "enum": [
              "not_started",
              "done_today",
              "due_today",
              "freeze_pending",
              "paused"
            ]
          },
          "freezeAvailableThisWeek": {
            "type": "boolean"
          }
        }
      },
      "achievements": {
        "type": "array",
        "items": {
          "$ref": "Achievement"
        }
      },
      "byChannel": {
        "type": "object",
        "required": [
          "email",
          "voice",
          "web"
        ],
        "properties": {
          "email": {
            "$ref": "ChannelAccuracy"
          },
          "voice": {
            "$ref": "ChannelAccuracy"
          },
          "web": {
            "$ref": "ChannelAccuracy"
          }
        }
      },
      "byCategory": {
        "type": "array",
        "items": {
          "type": "object",
          "required": [
            "category",
            "seen",
            "caught"
          ],
          "properties": {
            "category": {
              "$ref": "IndicatorCategory"
            },
            "seen": {
              "type": "integer",
              "minimum": 0
            },
            "caught": {
              "type": "integer",
              "minimum": 0
            }
          }
        }
      },
      "calibration": {
        "$ref": "Calibration"
      },
      "today": {
        "type": "object",
        "required": [
          "reviewXpLeft",
          "analysisXpLeft"
        ],
        "properties": {
          "reviewXpLeft": {
            "type": "integer",
            "minimum": 0
          },
          "analysisXpLeft": {
            "type": "integer",
            "minimum": 0
          }
        }
      },
      "timeZone": {
        "$ref": "TimeZone"
      }
    }
  },
  "RecordAnswer": {
    "type": "object",
    "required": [
      "correct",
      "tier"
    ],
    "properties": {
      "correct": {
        "type": "boolean"
      },
      "tier": {
        "type": "integer",
        "minimum": 1,
        "maximum": 3
      },
      "revisit": {
        "type": "boolean"
      }
    }
  },
  "RecordsCursor": {
    "type": "string",
    "pattern": "^[0-9]{1,9}\\.[0-9]{1,9}$"
  },
  "RedFlag": {
    "type": "object",
    "required": [
      "category",
      "evidence"
    ],
    "properties": {
      "category": {
        "$ref": "IndicatorCategory"
      },
      "evidence": {
        "type": "string"
      }
    }
  },
  "ReviewItem": {
    "type": "object",
    "required": [
      "scenario",
      "missedAt"
    ],
    "properties": {
      "scenario": {
        "$ref": "Scenario"
      },
      "missedAt": {
        "type": "string"
      },
      "attempts": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "ReviewResult": {
    "type": "object",
    "required": [
      "verdict",
      "correct",
      "answer",
      "redFlags",
      "explanation",
      "xpAwarded",
      "level",
      "levelsGained"
    ],
    "properties": {
      "verdict": {
        "$ref": "Verdict"
      },
      "correct": {
        "type": "boolean"
      },
      "answer": {
        "$ref": "Verdict"
      },
      "redFlags": {
        "type": "array",
        "items": {
          "$ref": "RedFlag"
        }
      },
      "explanation": {
        "type": "string"
      },
      "xpAwarded": {
        "type": "integer",
        "minimum": 0
      },
      "level": {
        "$ref": "LevelProgress"
      },
      "levelsGained": {
        "$ref": "LevelsGained"
      },
      "difficulty": {
        "$ref": "Difficulty"
      },
      "attempt": {
        "type": "integer",
        "minimum": 1
      }
    }
  },
  "Revisit": {
    "type": "object",
    "required": [
      "lastSeenOn",
      "daysSinceSeen"
    ],
    "properties": {
      "lastSeenOn": {
        "type": "string",
        "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
      },
      "daysSinceSeen": {
        "type": "integer",
        "minimum": 0
      }
    }
  },
  "Round": {
    "type": "object",
    "required": [
      "id",
      "status",
      "openedAt",
      "expiresAt",
      "timeZone",
      "items"
    ],
    "properties": {
      "id": {
        "$ref": "RoundId"
      },
      "status": {
        "type": "string",
        "enum": [
          "open",
          "expired",
          "closed"
        ]
      },
      "openedAt": {
        "type": "string"
      },
      "expiresAt": {
        "type": "string"
      },
      "timeZone": {
        "$ref": "TimeZone"
      },
      "items": {
        "type": "array",
        "maxItems": 8,
        "items": {
          "$ref": "RoundItem"
        }
      },
      "corrections": {
        "$ref": "RoundCorrections"
      },
      "kind": {
        "$ref": "RoundKind"
      }
    }
  },
  "RoundAnswerResult": {
    "type": "object",
    "required": [
      "verdict",
      "correct",
      "answer",
      "redFlags",
      "explanation",
      "xpAwarded"
    ],
    "properties": {
      "verdict": {
        "$ref": "Verdict"
      },
      "correct": {
        "type": "boolean"
      },
      "answer": {
        "$ref": "Verdict"
      },
      "redFlags": {
        "type": "array",
        "items": {
          "$ref": "RedFlag"
        }
      },
      "explanation": {
        "type": "string"
      },
      "xpAwarded": {
        "type": "integer",
        "minimum": 0
      },
      "difficulty": {
        "$ref": "Difficulty"
      },
      "level": {
        "$ref": "LevelProgress"
      },
      "levelsGained": {
        "$ref": "LevelsGained"
      },
      "module": {
        "$ref": "ModuleChange"
      },
      "corrections": {
        "$ref": "RoundCorrections"
      },
      "revisit": {
        "$ref": "Revisit"
      }
    }
  },
  "RoundCorrections": {
    "type": "object",
    "required": [
      "phase",
      "pending"
    ],
    "properties": {
      "phase": {
        "type": "string",
        "enum": [
          "answering",
          "correcting",
          "done"
        ]
      },
      "pending": {
        "type": "array",
        "maxItems": 8,
        "items": {
          "$ref": "ScenarioId"
        }
      }
    }
  },
  "RoundId": {
    "type": "string",
    "pattern": "^[a-z0-9-]{8,64}$"
  },
  "RoundItem": {
    "type": "object",
    "required": [
      "scenario"
    ],
    "properties": {
      "scenario": {
        "$ref": "Scenario"
      },
      "result": {
        "$ref": "RoundAnswerResult"
      },
      "correction": {
        "$ref": "ItemCorrection"
      }
    }
  },
  "RoundKind": {
    "open": true,
    "type": "string",
    "enum": [
      "practice",
      "fix_it_check"
    ],
    "pattern": "^[a-z][a-z0-9_]{0,63}$"
  },
  "RoundStart": {
    "type": "object",
    "required": [
      "round"
    ],
    "properties": {
      "round": {
        "$ref": "Round"
      },
      "closedRound": {
        "$ref": "RoundSummary"
      }
    }
  },
  "RoundStatus": {
    "type": "string",
    "enum": [
      "counts",
      "too_few_fresh",
      "too_small",
      "abandoned"
    ]
  },
  "RoundSummary": {
    "type": "object",
    "required": [
      "roundId",
      "status",
      "closedAt",
      "xp",
      "totalXp",
      "level",
      "levelsGained",
      "calibration",
      "streak",
      "achievementsEarned"
    ],
    "properties": {
      "roundId": {
        "$ref": "RoundId"
      },
      "status": {
        "$ref": "RoundStatus"
      },
      "closedAt": {
        "type": "string"
      },
      "xp": {
        "type": "object",
        "required": [
          "answers",
          "completionBonus",
          "firstRoundBonus",
          "total"
        ],
        "properties": {
          "answers": {
            "type": "integer",
            "minimum": 0
          },
          "completionBonus": {
            "type": "integer",
            "minimum": 0
          },
          "firstRoundBonus": {
            "type": "integer",
            "minimum": 0
          },
          "total": {
            "type": "integer",
            "minimum": 0
          }
        }
      },
      "totalXp": {
        "type": "integer",
        "minimum": 0
      },
      "level": {
        "$ref": "LevelProgress"
      },
      "levelsGained": {
        "type": "array",
        "items": {
          "type": "integer",
          "minimum": 2,
          "maximum": 20
        }
      },
      "calibration": {
        "$ref": "Calibration"
      },
      "streak": {
        "type": "object",
        "required": [
          "change",
          "days",
          "longest"
        ],
        "properties": {
          "change": {
            "type": "string",
            "enum": [
              "extended",
              "freeze_used",
              "reset",
              "already_counted",
              "not_counted"
            ]
          },
          "days": {
            "type": "integer",
            "minimum": 0
          },
          "longest": {
            "type": "integer",
            "minimum": 0
          },
          "frozenDay": {
            "type": "string"
          },
          "milestone": {
            "type": "integer",
            "enum": [
              3,
              7,
              30,
              100
            ]
          }
        }
      },
      "achievementsEarned": {
        "type": "array",
        "items": {
          "$ref": "Achievement"
        }
      }
    }
  },
  "Scenario": {
    "oneOf": [
      {
        "$ref": "EmailScenario"
      },
      {
        "$ref": "VoiceScenario"
      },
      {
        "$ref": "WebScenario"
      }
    ],
    "discriminator": {
      "propertyName": "type",
      "mapping": {
        "email": "EmailScenario",
        "voice": "VoiceScenario",
        "web": "WebScenario"
      }
    }
  },
  "ScenarioId": {
    "type": "string",
    "pattern": "^[a-z0-9-]{8,64}$"
  },
  "ScenarioType": {
    "type": "string",
    "enum": [
      "email",
      "voice",
      "web"
    ]
  },
  "SubscriptionStatus": {
    "type": "string",
    "enum": [
      "none",
      "active",
      "past_due",
      "canceled"
    ]
  },
  "TimeZone": {
    "type": "string",
    "minLength": 1,
    "maxLength": 64,
    "pattern": "^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$"
  },
  "TypeStats": {
    "type": "object",
    "required": [
      "attempts",
      "correct",
      "difficulty"
    ],
    "properties": {
      "attempts": {
        "type": "integer",
        "minimum": 0
      },
      "correct": {
        "type": "integer",
        "minimum": 0
      },
      "difficulty": {
        "$ref": "Difficulty"
      }
    }
  },
  "Verdict": {
    "type": "string",
    "enum": [
      "phishing",
      "legitimate"
    ]
  },
  "VoiceContent": {
    "type": "object",
    "required": [
      "callerId",
      "claimedIdentity",
      "transcript"
    ],
    "properties": {
      "callerId": {
        "type": "string"
      },
      "claimedIdentity": {
        "type": "string"
      },
      "transcript": {
        "type": "string",
        "maxLength": 2800
      },
      "audioUrl": {
        "type": "string"
      }
    }
  },
  "VoiceScenario": {
    "type": "object",
    "required": [
      "id",
      "type",
      "organization",
      "content"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "type": {
        "const": "voice"
      },
      "difficulty": {
        "$ref": "Difficulty"
      },
      "organization": {
        "$ref": "Organization"
      },
      "content": {
        "$ref": "VoiceContent"
      }
    }
  },
  "WaitlistReceipt": {
    "type": "object",
    "required": [
      "status"
    ],
    "properties": {
      "status": {
        "type": "string",
        "enum": [
          "received"
        ]
      }
    }
  },
  "WebContent": {
    "type": "object",
    "required": [
      "url",
      "pageTitle",
      "brandName",
      "formFields",
      "submitLabel"
    ],
    "properties": {
      "url": {
        "type": "string"
      },
      "pageTitle": {
        "type": "string"
      },
      "brandName": {
        "type": "string"
      },
      "formFields": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "submitLabel": {
        "type": "string"
      },
      "notice": {
        "type": "string"
      }
    }
  },
  "WebhookReceipt": {
    "type": "object",
    "required": [
      "received",
      "duplicate"
    ],
    "properties": {
      "received": {
        "type": "boolean"
      },
      "duplicate": {
        "type": "boolean"
      }
    }
  },
  "WebScenario": {
    "type": "object",
    "required": [
      "id",
      "type",
      "organization",
      "content"
    ],
    "properties": {
      "id": {
        "$ref": "ScenarioId"
      },
      "type": {
        "const": "web"
      },
      "difficulty": {
        "$ref": "Difficulty"
      },
      "organization": {
        "$ref": "Organization"
      },
      "content": {
        "$ref": "WebContent"
      }
    }
  }
}
