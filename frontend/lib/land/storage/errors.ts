import type { ValidationIssue } from "../types";

export type LandStorageErrorCode =
  /** Input failed validation; `issues` / `property` say what. */
  | "validation"
  /** The farm or field does not exist (any more). */
  | "not_found"
  /** IndexedDB cannot be used here (disabled, private mode, unsupported browser, newer DB version). */
  | "unavailable"
  /** Another open tab is holding an older version of the database. */
  | "blocked"
  /** The browser refused to store more data. */
  | "quota"
  | "unknown";

/** Every repository failure is a LandStorageError with a plain-English `message` safe to show to users. */
export class LandStorageError extends Error {
  readonly code: LandStorageErrorCode;
  /** Name of the offending input property for validation errors, e.g. "name" or "boundary". */
  readonly property?: string;
  /** Geometry issues reported by the boundary validator. */
  readonly issues: ValidationIssue[];

  constructor(
    code: LandStorageErrorCode,
    message: string,
    opts: { property?: string; issues?: ValidationIssue[]; cause?: unknown } = {},
  ) {
    super(message, opts.cause === undefined ? undefined : { cause: opts.cause });
    this.name = "LandStorageError";
    this.code = code;
    this.property = opts.property;
    this.issues = opts.issues ?? [];
  }
}

export function isLandStorageError(e: unknown): e is LandStorageError {
  return e instanceof LandStorageError;
}

/** Map anything thrown by IndexedDB (DOMException names) to a LandStorageError. */
export function toLandStorageError(e: unknown): LandStorageError {
  if (e instanceof LandStorageError) return e;
  const name = typeof e === "object" && e !== null && "name" in e ? String((e as { name: unknown }).name) : "";
  switch (name) {
    case "QuotaExceededError":
      return new LandStorageError(
        "quota",
        "Your browser has run out of storage space for this site. Free up space or export your fields, then try again.",
        { cause: e },
      );
    case "VersionError":
      return new LandStorageError(
        "unavailable",
        "Your saved fields were created by a newer version of this app. Reload the page to update.",
        { cause: e },
      );
    case "InvalidStateError":
    case "SecurityError":
    case "UnknownError":
    case "NotAllowedError":
      return new LandStorageError(
        "unavailable",
        "This browser does not allow saving data on this device (private browsing or storage disabled). Changes will be lost when the page closes.",
        { cause: e },
      );
    default:
      return new LandStorageError("unknown", "Saving to this device failed unexpectedly. Please try again.", { cause: e });
  }
}
