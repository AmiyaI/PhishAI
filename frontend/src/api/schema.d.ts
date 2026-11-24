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
         * @description The taxonomy used for red flags, coaching and adaptive targeting. Request-based categories name what a message asks the learner to do (the ask), the strongest sign of phishing: credential_request, payment_or_gift_card_request, unexpected_attachment, code_request, money_transfer_request, remote_access_request, personal_information_request, callback_request and secrecy_request (the last six added in 1.5.0).
         *     This enum is open (x-open-enum): a minor version may add a value, and the API may return it before a client built from an older version of this file knows it. Clients must accept any value that matches the pattern, show an unknown one as a generic warning sign and count it with other unknown ones, and must not reject the response. Every other enum in this contract is closed.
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
            difficulty: components["schemas"]["Difficulty"];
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
            difficulty: components["schemas"]["Difficulty"];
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
            difficulty: components["schemas"]["Difficulty"];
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
        };
        Problem: {
            /** @description URN of the form urn:phishai:problem:<code>. */
            type: string;
            title: string;
            status: number;
            /** @enum {string} */
            code: "validation_error" | "unauthenticated" | "not_found" | "conflict" | "content_blocked" | "quota_exceeded" | "upstream_error" | "internal_error" | "service_unavailable";
            detail?: string;
            requestId?: string;
            /** @description Present exactly when `code` is `quota_exceeded`: which daily limit refused the call. Nothing was counted. */
            quota?: {
                /**
                 * @description `model` counts generateScenario and analyzeMessage together; `audio` counts speech synthesis that runs (cached audio is free).
                 * @enum {string}
                 */
                kind: "model" | "audio";
                /**
                 * @description `user`: this account used its own limit. `global`: all accounts together used the shared limit, whatever this account used.
                 * @enum {string}
                 */
                scope: "user" | "global";
            };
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
        /** @description Either storage stayed busy through the server's retries (problem details with code `service_unavailable` and a `Retry-After` header; nothing was saved or counted) or API Gateway could not reach the application (`GatewayError`). */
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
}
