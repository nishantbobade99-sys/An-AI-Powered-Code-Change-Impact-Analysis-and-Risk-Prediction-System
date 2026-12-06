export function loginUser(email: string, mfaCode?: string) {
  return { ok: Boolean(email), email, mfa: Boolean(mfaCode) };
}
