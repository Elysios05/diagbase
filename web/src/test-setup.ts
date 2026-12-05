// Runs before every test file.
import "@testing-library/jest-dom/vitest"; // matchers such as toBeInTheDocument()
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Unmount what a test rendered so the next test starts from an empty page.
afterEach(cleanup);
