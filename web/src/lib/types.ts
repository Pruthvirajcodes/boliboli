// Friendly names for the types generated from the API (scripts/gen-types.sh).
import type { components, paths } from "./api.gen";

type S = components["schemas"];
export type Intent = S["Intent"];
export type Shop = S["Shop"];
export type Fact = S["Fact"];
export type Cost = S["Cost"];
export type Health = S["Health"];
export type Language = Shop["language"];
export type CallStatus = S["CallEnded"]["status"];
export type LiveEvent =
  paths["/api/events/schema"]["get"]["responses"][200]["content"]["application/json"][number];
