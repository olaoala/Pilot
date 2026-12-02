import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { DEMO_TOKEN, demoClient } from "../api/demo";

const TOKEN_KEY = "autopilot.session";

type Session = {
  /** null while we read the saved token from the keychain. */
  ready: boolean;
  token: string | null;
  signIn: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);

  useEffect(() => {
    SecureStore.getItemAsync(TOKEN_KEY)
      .then((t) => setToken(t))
      .finally(() => setReady(true));
  }, []);

  const signIn = useCallback(async (t: string) => {
    await SecureStore.setItemAsync(TOKEN_KEY, t);
    setToken(t);
  }, []);

  const signOut = useCallback(async () => {
    const t = token;
    setToken(null);
    await SecureStore.deleteItemAsync(TOKEN_KEY);
    if (t === DEMO_TOKEN) await demoClient().signOut();
    else if (t) api(t).signOut().catch(() => undefined); // best effort; the token is gone locally either way
  }, [token]);

  const value = useMemo(() => ({ ready, token, signIn, signOut }), [ready, token, signIn, signOut]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession must be used inside SessionProvider");
  return s;
}

/** The API, bound to the signed-in person, or sample data in demo mode. */
/** True when the person is trying the app with sample data instead of an account. */
export function useIsDemo() {
  return useSession().token === DEMO_TOKEN;
}

export function useApi() {
  const { token } = useSession();
  return useMemo(() => (token === DEMO_TOKEN ? demoClient() : api(token)), [token]);
}
