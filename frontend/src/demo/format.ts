import { moment } from "./schemas";

// A time of the record, written to the second in UTC.
export function formatUtc(iso: string): string {
  const text = new Date(iso).toISOString();
  return `${text.slice(0, 10)} ${text.slice(11, 19)} UTC`;
}

// A time the page may write: the rule is the one the schema holds.
export function isValidMoment(iso: string): boolean {
  return moment.safeParse(iso).success;
}
