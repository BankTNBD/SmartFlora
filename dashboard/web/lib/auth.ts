"use client";
import { GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut as fbSignOut, type User } from "firebase/auth";
import { useEffect, useState } from "react";
import { auth, configured } from "./firebase";

export type Session = { status: "loading" } | { status: "signed-out" } | { status: "signed-in"; user: User };

export function useSession(): Session {
  const [session, setSession] = useState<Session>({ status: "loading" });
  useEffect(() => {
    if (!configured) return;
    return onAuthStateChanged(auth, (user) => setSession(user ? { status: "signed-in", user } : { status: "signed-out" }));
  }, []);
  return session;
}

/** Resolves with an error message when sign-in fails, or null (also when the user closes the popup). */
export async function signIn(): Promise<string | null> {
  try {
    await signInWithPopup(auth, new GoogleAuthProvider());
    return null;
  } catch (e) {
    const code = (e as { code?: string }).code;
    return code === "auth/popup-closed-by-user" || code === "auth/cancelled-popup-request" ? null : ((e as Error).message ?? "error");
  }
}

export const signOut = () => fbSignOut(auth);
