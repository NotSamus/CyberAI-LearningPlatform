"use client";
import { useEffect, useState } from "react";
import { cachedMe, getMe, type Me } from "@/lib/api";

// The logged-in account, or null while loading. Only used to decide what to show: the server
// checks the account again on every request. One request per page load, shared (lib/api.ts getMe).
export function useMe(): Me | null {
  const [me, setMe] = useState<Me | null>(cachedMe);
  useEffect(() => {
    let live = true;
    getMe().then((m) => live && setMe(m), () => live && setMe(null));
    return () => { live = false; };
  }, []);
  return me;
}
