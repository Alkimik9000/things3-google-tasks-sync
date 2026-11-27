// Google lists are shown by the name of the Things list they are bound to.

const BUCKET_NAMES: Record<string, string> = {
  inbox: "Inbox",
  today: "Today",
  upcoming: "Upcoming",
  anytime: "Anytime",
  someday: "Someday",
};

export function listNamesFromBindings(bindings: Record<string, string>): Record<string, string> {
  const names: Record<string, string> = {};
  for (const bucket of Object.keys(BUCKET_NAMES)) {
    const list_id: string | undefined = bindings[bucket];
    if (list_id) {
      names[list_id] = names[list_id] ? names[list_id] + " + " + BUCKET_NAMES[bucket] : BUCKET_NAMES[bucket];
    }
  }
  return names;
}

export function bucketName(bucket: string): string {
  return BUCKET_NAMES[bucket] ?? bucket;
}

export const BUCKET_ORDER: string[] = Object.keys(BUCKET_NAMES);
