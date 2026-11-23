import { getApp, getApps, initializeApp } from "firebase/app";
import { connectAuthEmulator, getAuth } from "firebase/auth";
import { connectFirestoreEmulator, getFirestore } from "firebase/firestore";

// Web app config from the Firebase console (Project settings > Your apps). Not secrets, but they differ per
// project, so they come from the environment (see .env.example). NEXT_PUBLIC_ variables must be read by name.
const config = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

export const configured = Object.values(config).every(Boolean);

// When the config is missing the app shows a setup message instead of initialising Firebase.
const app = configured ? (getApps().length ? getApp() : initializeApp(config)) : null;
export const db = app ? getFirestore(app) : (null as never);
export const auth = app ? getAuth(app) : (null as never);

// Local testing against the Firebase Emulator Suite instead of the real project: set NEXT_PUBLIC_FIREBASE_EMULATOR_HOST
// (for example 127.0.0.1). Firestore is expected on 8080 and Auth on 9099, the emulators' defaults.
const emulatorHost = process.env.NEXT_PUBLIC_FIREBASE_EMULATOR_HOST;
export const emulator = Boolean(app && emulatorHost);
if (app && emulatorHost) {
  try {
    connectFirestoreEmulator(db, emulatorHost, 8080);
    connectAuthEmulator(auth, `http://${emulatorHost}:9099`, { disableWarnings: true });
  } catch {
    // Already connected (hot reload re-runs this module).
  }
}
