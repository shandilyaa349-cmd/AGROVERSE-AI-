const ASK_DRAFT_KEY = "agroverse:home-ask-draft";

// Keep a homepage question out of URLs and hand it to ASK in the same tab.
export function saveHomeAskDraft(question: string): boolean {
  try {
    window.sessionStorage.setItem(ASK_DRAFT_KEY, question);
    return true;
  } catch {
    return false;
  }
}

export function takeHomeAskDraft(): string {
  try {
    const draft = window.sessionStorage.getItem(ASK_DRAFT_KEY) ?? "";
    window.sessionStorage.removeItem(ASK_DRAFT_KEY);
    return draft;
  } catch {
    return "";
  }
}
