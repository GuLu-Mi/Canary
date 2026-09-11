import "@testing-library/jest-dom/vitest";

// React Query cancellation uses Node's fetch/Request in jsdom tests.
import { transferableAbortController } from "node:util";
const controller = transferableAbortController();
globalThis.AbortController = controller.constructor as typeof AbortController;
globalThis.AbortSignal = controller.signal.constructor as typeof AbortSignal;
