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
      "difficulty",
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
      "practice"
    ],
    "properties": {
      "totalXp": {
        "type": "integer",
        "minimum": 0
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
      "level": {
        "$ref": "LevelProgress"
      },
      "levelsGained": {
        "$ref": "LevelsGained"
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
      }
    }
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
      "difficulty",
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
  "WebScenario": {
    "type": "object",
    "required": [
      "id",
      "type",
      "difficulty",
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
