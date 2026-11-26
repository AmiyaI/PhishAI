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
         * Join the waitlist while account sign up is closed. Public, and never calls a model.
         * @description Open only while the environment's sign up mode is `waitlist` (account sign up is then closed at the user pool, and existing accounts still sign in). In `open` mode the answer is 409 `signup_open`: create an account instead.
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
         * @description Items are ones the learner has never been served, by scenario or by template, 3 to 5 of them legitimate. Starting a round closes the learner's open round first, which is recorded (abandoned unless every item was answered before it expired) and returned as `closedRound`. Safe to retry: the client chooses `roundId`, and a request that repeats an id the learner already used returns that round with 200 instead of starting another. When the pool cannot give the learner a round that counts, the answer is 409 `pool_exhausted` with the number of new scenarios needed before a round can start (addPracticePoolItem), or 409 `out_of_practice` when the learner has met every scenario that can be made for now; a smaller round is served, never a padded one.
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
        /** The learner's open round, with the results of the items answered so far. */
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
         * @description The server grades the verdict, measures the answer time and pays the item's XP in the same write. Only the first verdict for an item is recorded; a repeat, also after the round closed, returns that first result (its `verdict` shows what was recorded) and pays nothing more.
         */
        post: operations["answerRoundItem"];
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
         * @description Closes the round now; items still unanswered count as misses and make it abandoned. A round whose items were all answered before it expired counts as finished when its last item was answered, whenever this request arrives. Safe to retry: a closed round returns the summary recorded when it closed.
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
        /** XP, level, streak, achievements, accuracy and how the learner's verdicts lean. */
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
         * @description A correct review is recorded once; a repeat returns it and pays nothing more. A wrong review leaves the item to review again.
         */
        post: operations["answerReviewItem"];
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
         *     This enum is open (x-open-enum): a minor version may add a value, and the API may return it before a client built from an older version of this file knows it. Clients must accept any value that matches the pattern, show an unknown one as a generic warning sign and count it with other unknown ones, and must not reject the response. Every enum in this contract is closed except this one, ProblemCode and QuotaKind.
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
        };
        RoundStart: {
            round: components["schemas"]["Round"];
            /** @description The learner's previously open round, closed by this start. Absent when none was open. */
            closedRound?: components["schemas"]["RoundSummary"];
        };
        Round: {
            id: components["schemas"]["RoundId"];
            /**
             * @description `open`: answers are accepted. `expired`: still the learner's open round, but past `expiresAt`, so answers are refused (409); start a new round, which closes it. `closed`: recorded (a replayed start of a closed round).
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
        };
        RoundItem: {
            scenario: components["schemas"]["Scenario"];
            /** @description Present once the item has been answered. */
            result?: components["schemas"]["RoundAnswerResult"];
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
            /** @description The learner's level now, after this answer's XP. Present in the answerRoundItem response; absent on the answered items of a round (getCurrentRound, startRound). */
            level?: components["schemas"]["LevelProgress"];
            /** @description Present exactly when `level` is. */
            levelsGained?: components["schemas"]["LevelsGained"];
        };
        /**
         * @description `counts`: every item answered before the round expired, with at least 3 new items of each class; it earns the round bonuses, a streak day and the round achievements. `too_few_fresh` and `too_small`: finished, but with fewer than 3 new items (or items) of a class. `abandoned`: not every item was answered in time. Answers earn their XP whatever the status.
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
        };
        /** @description Levels this request reached, lowest first; empty when it crossed none, and for a repeat that earned nothing. Show a level-up when it is not empty. */
        LevelsGained: number[];
        /** @description Whether this learner can start a round that counts, in aggregate counts only (never per class, so the split of the next round stays hidden). */
        Practice: {
            /**
             * @description `ready`: startRound serves a round now. `preparing`: `itemsNeeded` more new scenarios are needed first; each addPracticePoolItem call generates one (10 to 30 seconds), as far as `fillsAvailable` allows today. `out_of_practice`: the learner has met every scenario that can be made for a class a round needs, so no fill helps until scenarios are added to the library; reviews of misses and the analyzer still earn XP (`today` in getProgression).
             * @enum {string}
             */
            status: "ready" | "preparing" | "out_of_practice";
            /** @description New scenarios needed before startRound can serve a round; 0 when ready. */
            itemsNeeded: number;
            /** @description Fills (addPracticePoolItem) this learner's and everyone's `pool` limits still allow today, read now; 0 when either is used up until midnight UTC. Not a promise: other learners share the global limit. */
            fillsAvailable: number;
            /** @description At most this many more rounds of scenarios new to this learner can be made from the current library (in the pool or still to be generated): each needs 8 items with at least 3 of each class. An upper bound; with rounds of 3 to 5 of each class it is usually a few fewer. 0 when out of practice. */
            freshRoundsLeft: number;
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
        };
        /**
         * @description Which consent text the visitor agreed to, recorded with the entry. The text of each version is kept with the site (frontend/src/features/waitlist/consent.ts). A new text is a new value, added to the contract before the site shows it.
         * @enum {string}
         */
        WaitlistConsentVersion: "2026-11-25";
        /**
         * @description Where the visitor came from, coarsely, as the site maps the `utm_medium` of the address the visitor arrived with onto these values (an unrecognised medium is `other`): never a campaign or source name, a referrer or anything else. Omitted when the address has no `utm_medium`.
         * @enum {string}
         */
        WaitlistSource: "direct" | "search" | "social" | "ads" | "email" | "referral" | "other";
        WaitlistReceipt: {
            /** @enum {string} */
            status: "received";
        };
        /**
         * @description What went wrong, the most specific signal of a problem (branch on the HTTP status first). `signup_open` and `waitlist_full` (1.7.0) are returned only by joinWaitlist.
         *
         *     Open (x-open-enum) since 1.7.0, like IndicatorCategory: a minor version may add a code, returned only by an operation of that version or later. A client must not reject a problem whose code it does not know: it treats it as a problem without a known code (by its HTTP status, then a generic message).
         * @enum {string}
         */
        ProblemCode: ("validation_error" | "unauthenticated" | "not_found" | "conflict" | "content_blocked" | "quota_exceeded" | "upstream_error" | "internal_error" | "service_unavailable" | "pool_exhausted" | "out_of_practice" | "signup_open" | "waitlist_full") | (string & Record<never, never>);
        /**
         * @description Which daily limit a quota_exceeded problem names. `model` counts generateScenario and analyzeMessage together; `audio` counts speech synthesis that runs (cached audio is free); `pool` counts paid calls for the shared practice pool (addPracticePoolItem, and the scheduled filler's fills and voice clips under its own cap); `waitlist` (1.7.0) counts joinWaitlist requests, per network and across everyone.
         *
         *     Open (x-open-enum) since 1.7.0, as ProblemCode: a client must not reject a problem whose quota kind it does not know.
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
                /**
                 * @description `user`: this caller used its own limit (the account, or for `waitlist` the network the request came from). `global`: everyone together used the shared limit, whatever this caller used.
                 * @enum {string}
                 */
                scope: "user" | "global";
            };
            /** @description Present exactly when `code` is `pool_exhausted` (status `preparing`: how many new scenarios are needed and how many fills today's limits allow) or `out_of_practice` (status `out_of_practice`), as getProgression reports it. */
            practice?: components["schemas"]["Practice"];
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
            /** @description `pool_exhausted`: the pool holds too few scenarios this learner has not seen yet. The `practice` member says how many new scenarios are needed before a round can start and how many fills today's limits allow. `out_of_practice`: the learner has met every scenario that can be made for one of the classes a round needs, so no fill can help until new premises are added to the scenario library; show it as its own state, not an error. Nothing was changed. */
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
    completeRound: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                roundId: components["parameters"]["RoundId"];
            };
            cookie?: never;
        };
        requestBody?: never;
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
                    "application/json": components["schemas"]["ReviewResult"];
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
}
