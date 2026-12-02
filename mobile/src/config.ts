import Constants from "expo-constants";

const extra = (Constants.expoConfig?.extra ?? {}) as { apiUrl?: string };

/** Where the Autopilot server lives. Change `extra.apiUrl` in app.json to point elsewhere. */
export const API_URL: string = extra.apiUrl ?? "https://autopilot-api.fly.dev";
