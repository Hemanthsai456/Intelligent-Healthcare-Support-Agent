import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";

// Node 25 and newer have a localStorage of their own, which is empty without a file and hides jsdom's.
const page = (globalThis as { jsdom?: { window: Window } }).jsdom?.window;
if (page && !window.localStorage) Object.defineProperty(window, "localStorage", { value: page.localStorage, configurable: true });

afterEach(() => sessionStorage.clear());
