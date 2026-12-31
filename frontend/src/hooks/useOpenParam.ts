import { useEffect } from "react";
import { useLocation, useSearchParams } from "react-router-dom";

/** Opens the record named by `?open=` in the address, each time such a link is followed. */
export function useOpenParam(open: (number: string) => void) {
  const [params] = useSearchParams();
  const { key } = useLocation();
  const number = params.get("open");
  useEffect(() => {
    if (number) open(number);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` changes when the same link is followed again
  }, [number, key]);
}
