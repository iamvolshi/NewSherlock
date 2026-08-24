// Firebase client config for the sherlock-xprize web app (sherlock-ui).
//
// PLACEHOLDER: replace apiKey below with the value from the Firebase console:
//   Project Settings -> General -> Your apps -> sherlock-ui -> Config.
// The other fields are derivable from the project and are intentionally NOT
// secrets (apiKey is a public browser key tied to the enabled APIs).
export const firebaseConfig = {
  apiKey: "<YOUR_WEB_API_KEY_FROM_FIREBASE_CONSOLE>",
  authDomain: "sherlock-xprize.firebaseapp.com",
  projectId: "sherlock-xprize",
  storageBucket: "sherlock-xprize.appspot.com",
  messagingSenderId: "621733676533",
  appId: "1:621733676533:web:ba4f26ca934952c85fccbc"
};

import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import { getAuth, GoogleAuthProvider } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: "select_account" });
