export type Notice = { tone: "success" | "error"; message: string };

export type Notify = (message: string, tone?: Notice["tone"]) => void;

export type View =
  | "overview"
  | "knowledge"
  | "apps"
  | "chat"
  | "jobs"
  | "evaluations"
  | "organization"
  | "settings";
