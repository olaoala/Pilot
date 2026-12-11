import Constants from "expo-constants";

const extra = (Constants.expoConfig?.extra ?? {}) as { apiUrl?: string };

/**
 * Where the Robin server lives. `EXPO_PUBLIC_API_URL` (set when starting Expo) wins, so the app can
 * point at a different host without a code change; otherwise `extra.apiUrl` in app.json.
 */
export const API_URL: string = process.env.EXPO_PUBLIC_API_URL || extra.apiUrl || "https://autopilot-api.fly.dev";
