"use client";
import { GoogleAuthProvider, onAuthStateChanged, signInWithCredential, signInWithPopup, signOut as fbSignOut, type User } from "firebase/auth";
import { useEffect, useState } from "react";
import { auth, configured, emulator } from "./firebase";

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
    // The Auth emulator's popup needs a real Google-style opener window and often fails ("No matching frame"). Against
    // the emulator, sign in with a fake Google credential instead: it accepts an unsigned JSON "id token".
    // The email must be on the allowlist (allowed_users/{email}); the default matches the emulator seed data.
    if (emulator) {
      const email = process.env.NEXT_PUBLIC_EMULATOR_EMAIL ?? "tester@example.com";
      await signInWithCredential(auth, GoogleAuthProvider.credential(JSON.stringify({ sub: email, email, email_verified: true })));
      return null;
    }
    await signInWithPopup(auth, new GoogleAuthProvider());
    return null;
  } catch (e) {
    const code = (e as { code?: string }).code;
    return code === "auth/popup-closed-by-user" || code === "auth/cancelled-popup-request" ? null : ((e as Error).message ?? "error");
  }
}

export const signOut = () => fbSignOut(auth);
