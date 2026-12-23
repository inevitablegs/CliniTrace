"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ApiError, api, friendlyError, setApiUser } from "./api";
import type { Health, Me, Permission } from "./types";

const STORAGE_KEY = "clinitrace.user";

const FALLBACK_DISCLAIMER =
  "Decision support only. A qualified clinician must review every output. Prototype on SYNTHETIC data; not clinically validated.";

function readStoredUser(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredUser(user: string | null) {
  try {
    if (user) window.localStorage.setItem(STORAGE_KEY, user);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage blocked (private mode): keep the user in memory only */
  }
}

interface Session {
  /** false until localStorage has been read on the client */
  ready: boolean;
  user: string | null;
  me: Me | null;
  meError: string | null;
  health: Health | null;
  healthError: string | null;
  disclaimer: string;
  can: (perm: Permission) => boolean;
  signIn: (user: string) => void;
  signOut: () => void;
}

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [user, setUser] = useState<string | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    const stored = readStoredUser();
    setApiUser(stored);
    setUser(stored);
    setReady(true);
    api
      .health()
      .then(setHealth)
      .catch((e) => setHealthError(friendlyError(e)));
  }, []);

  useEffect(() => {
    if (!user) {
      setMe(null);
      return;
    }
    let cancelled = false;
    setMeError(null);
    api
      .me()
      .then((m) => {
        if (!cancelled) setMe(m);
      })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 401) {
          // stale or unknown user in storage: go back to the picker
          writeStoredUser(null);
          setApiUser(null);
          setUser(null);
        } else {
          setMeError(friendlyError(e));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const signIn = useCallback((u: string) => {
    writeStoredUser(u);
    setApiUser(u);
    setMe(null);
    setUser(u);
  }, []);

  const signOut = useCallback(() => {
    writeStoredUser(null);
    setApiUser(null);
    setMe(null);
    setUser(null);
  }, []);

  const value = useMemo<Session>(
    () => ({
      ready,
      user,
      me,
      meError,
      health,
      healthError,
      disclaimer: health?.disclaimer || FALLBACK_DISCLAIMER,
      can: (perm) => !!me?.permissions.includes(perm),
      signIn,
      signOut,
    }),
    [ready, user, me, meError, health, healthError, signIn, signOut],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}
