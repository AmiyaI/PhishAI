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
    "/v1/scenarios": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Generate a scenario targeted at the learner's weakest indicators. */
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
        /** Short lived URL for the synthesized audio of a voice scenario. */
        get: operations["getScenarioAudio"];
        put?: never;
        post?: never;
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
        /** The learner's totals, accuracy by channel and weakest indicators. */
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** @enum {string} */
        ScenarioType: "email" | "voice" | "web";
        /** @enum {string} */
        Verdict: "phishing" | "legitimate";
        /**
         * @description The taxonomy used for red flags, coaching and adaptive targeting.
         * @enum {string}
         */
        IndicatorCategory: "lookalike_domain" | "suspicious_link" | "urgency_or_threat" | "credential_request" | "payment_or_gift_card_request" | "sender_mismatch" | "impersonation" | "unexpected_attachment" | "too_good_to_be_true" | "poor_grammar_or_formatting";
        Difficulty: number;
        Scenario: {
            id: string;
            type: components["schemas"]["ScenarioType"];
            difficulty: components["schemas"]["Difficulty"];
            content: components["schemas"]["EmailContent"] | components["schemas"]["VoiceContent"] | components["schemas"]["WebContent"];
        };
        EmailContent: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "EmailContent";
            fromName: string;
            fromAddress: string;
            subject: string;
            /** @description Plain text. Rendered as text */
            body: string;
            linkText?: string;
            /** @description Displayed only. The app never navigates to it. */
            linkUrl?: string;
        };
        VoiceContent: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "VoiceContent";
            callerId: string;
            claimedIdentity: string;
            transcript: string;
            /** @description Present for demo scenarios, which ship with pre-rendered audio. */
            audioUrl?: string;
        };
        WebContent: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "WebContent";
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
            /** @description Indicators present in scenarios the learner got wrong, most missed first. */
            weakestIndicators: {
                category: components["schemas"]["IndicatorCategory"];
                missed: number;
                seen: number;
            }[];
            recent: {
                scenarioId: string;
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
        };
        Problem: {
            type: string;
            title: string;
            status: number;
            detail?: string;
            requestId?: string;
        };
    };
    responses: {
        /** @description RFC 9457 problem details. Never contains internal error text. */
        Problem: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
    };
    parameters: {
        ScenarioId: string;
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
            429: components["responses"]["Problem"];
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
            429: components["responses"]["Problem"];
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
            401: components["responses"]["Problem"];
            429: components["responses"]["Problem"];
            502: components["responses"]["Problem"];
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
            /** @description Graded result. A repeat submission returns the first result. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AttemptResult"];
                };
            };
            400: components["responses"]["Problem"];
            401: components["responses"]["Problem"];
            404: components["responses"]["Problem"];
        };
    };
    getScenarioAudio: {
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
                        expiresInSeconds: number;
                    };
                };
            };
            401: components["responses"]["Problem"];
            404: components["responses"]["Problem"];
            409: components["responses"]["Problem"];
            429: components["responses"]["Problem"];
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
            401: components["responses"]["Problem"];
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
            401: components["responses"]["Problem"];
            429: components["responses"]["Problem"];
            502: components["responses"]["Problem"];
        };
    };
}
