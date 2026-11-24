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
  }
}

/** The component schemas those responses refer to, by name. */
export const SCHEMAS: Readonly<Record<string, Schema>> = {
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
