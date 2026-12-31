const GREETING = /^(hi|hello|hey|dear)\b[^,.!\n]*[,.!\n]\s*/i;
const ASK =
  /^(we|i)(['’]d| would)?\s+(need|want|like|are looking for|am looking for)(\s+to)?(\s+(have|build|get|make))?\s+((an?|the|some)\s+)?/i;

/** A project name from the client's first sentence, so nobody has to type one. */
export function titleFrom(text: string, fileName = ""): string {
  const first =
    text
      .trim()
      .replace(GREETING, "")
      .split(/[.!?\n]/)[0] ?? "";
  const words = (first.replace(ASK, "") || fileName.replace(/\.[^.]+$/, "")).trim() || "New project";
  const short = words.length <= 60 ? words : words.slice(0, 61).replace(/\s+\S*$/, "");
  return short.charAt(0).toUpperCase() + short.slice(1);
}
