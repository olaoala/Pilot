import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api/client";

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
    if (t) api(t).signOut().catch(() => undefined); // best effort; the token is gone locally either way
  }, [token]);

  const value = useMemo(() => ({ ready, token, signIn, signOut }), [ready, token, signIn, signOut]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession must be used inside SessionProvider");
  return s;
}

/** The API, bound to the signed-in person. Signs out automatically if the server says the session ended. */
export function useApi() {
  const { token } = useSession();
  return useMemo(() => api(token), [token]);
}
