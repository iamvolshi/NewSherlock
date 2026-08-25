// Firebase client config for the sherlock-xprize web app (sherlock-ui).
// Sourced from `firebase apps:sdkconfig web 1:621733676533:web:ba4f26ca934952c85fccbc --project=sherlock-xprize`.
export const firebaseConfig = {
  apiKey: "AIzaSyAMOIqIApDlKMSjk5HH9Jj9wnzVNqdgIuM",
  authDomain: "sherlock-xprize.firebaseapp.com",
  projectId: "sherlock-xprize",
  storageBucket: "sherlock-xprize.firebasestorage.app",
  messagingSenderId: "621733676533",
  appId: "1:621733676533:web:ba4f26ca934952c85fccbc",
  measurementId: "G-BV8KQVQRLQ"
};

import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import { getAuth, GoogleAuthProvider } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: "select_account" });
