import { useEffect, useState } from "react";

import { api } from "./apiClient";

// One lookup per page load. This only decides what to show - the server checks every admin call.
let cached: Promise<boolean> | null = null;

export function useIsAdmin(): boolean {
  const [isAdmin, setIsAdmin] = useState(false);

  useEffect(() => {
    cached ??= api
      .getMe()
      .then((me) => me.is_admin)
      .catch(() => {
        cached = null; // try again on the next page rather than remembering a failure
        return false;
      });
    let active = true;
    cached.then((value) => active && setIsAdmin(value));
    return () => {
      active = false;
    };
  }, []);

  return isAdmin;
}
