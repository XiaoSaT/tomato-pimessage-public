export const API_PREFIX = "/pi-notify";
export const KINDS = ["ready", "failed", "cancelled", "waiting", "waiting_resolved"] as const;
export type EventKind = typeof KINDS[number];
export interface NotifyEvent {
  version: 1;
  eventId: string;
  kind: EventKind;
  project: string;
  projectId: string;
  session: string;
  sessionId: string;
  computer: string;
  occurredAt: number;
  elapsedMs: number;
  summary: string;
  relatesTo?: string;
}
export interface StoredEvent extends NotifyEvent { seq: number; receivedAt: number; }
export interface Page { events: StoredEvent[]; latestSeq: number; oldestSeq: number; truncated: boolean; hasMore: boolean; }
export const eventSchema = {
  type: "object", additionalProperties: false,
  required: ["version","eventId","kind","project","projectId","session","sessionId","computer","occurredAt","elapsedMs","summary"],
  properties: {
    version: {const: 1}, eventId: {type:"string",pattern:"^[a-f0-9-]{32,64}$"},
    kind: {type:"string",enum: KINDS},
    project: {type:"string",maxLength:100}, projectId:{type:"string",pattern:"^[a-f0-9]{32,64}$"},
    session: {type:"string",maxLength:100},sessionId:{type:"string",pattern:"^[a-f0-9]{32,64}$"},
    computer:{type:"string",maxLength:80}, occurredAt:{type:"integer",minimum:0,maximum:8640000000000000},
    elapsedMs:{type:"integer",minimum:0,maximum:31536000000}, summary:{type:"string",maxLength:500},
    relatesTo:{type:"string",pattern:"^[a-f0-9-]{32,64}$"}
  }
} as const;
export const titles: Record<EventKind,string> = {
  ready:"本轮结束",failed:"本轮出错",cancelled:"已取消",waiting:"需要你操作",waiting_resolved:"已处理"
};
