// Firebase client config for the sherlock-fire web app (sherlock-ui).
// Sourced from `firebase apps:sdkconfig web 1:17366315610:web:b7d596fff4726007219e63 --project=sherlock-fire`.
export const firebaseConfig = {
  apiKey: "AIzaSyAYWwfLG5C7ITLNrnaidUz4nVXeZe4hoqk",
  authDomain: "sherlock-fire.firebaseapp.com",
  projectId: "sherlock-fire",
  storageBucket: "sherlock-fire.firebasestorage.app",
  messagingSenderId: "17366315610",
  appId: "1:17366315610:web:b7d596fff4726007219e63"
};

import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import { getAuth, GoogleAuthProvider } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: "select_account" });
