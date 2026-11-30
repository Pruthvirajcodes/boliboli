// Friendly names for the types generated from the API (scripts/gen-types.sh).
import type { components } from "./api.gen";

type S = components["schemas"];
export type Shop = S["Shop"];
export type Health = S["Health"];
export type Language = Shop["language"];
export type Chip = S["Chip"];
export type CallSummary = S["CallSummary"];
export type Outcome = CallSummary["outcome"];
export type Answer = S["Answer"];
export type AnswerItem = S["AnswerItem"];
export type CachedResult = S["CachedResult"];
export type MasterSaid = S["MasterSaid"];

/** Everything that can happen on a thread, in the order it is streamed. */
export type ThreadEvent =
  | S["UserSaid"]
  | S["Understood"]
  | S["MasterSaid"]
  | S["RoundStarted"]
  | S["CallStarted"]
  | S["CallConnected"]
  | S["CallLine"]
  | S["CallEnded"]
  | S["CallSummarised"]
  | S["CachedResult"]
  | S["Answer"]
  | S["TurnDone"];
