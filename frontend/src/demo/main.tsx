import "./demo.css";
import { start } from "./start";

// The script of demo.html (ADR 0117, decision 3). It reads the one build
// variable and hands it to start. A value that is not a string counts as
// missing, and the page then says the record could not be read.
const host = document.getElementById("root");
if (host === null) throw new Error("The page has no root element.");

const raw: unknown = import.meta.env.AETHERGRID_DEMO_API_ORIGIN;
start(host, typeof raw === "string" ? raw : undefined);
