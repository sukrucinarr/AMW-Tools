import { BrandBoard } from "@/components/docpilot/brand-board";
import { DocPilotApp } from "@/components/docpilot/docpilot-app";

export default function App() {
  // /brand shows the brand system, drawn with the same components the app uses.
  if (window.location.pathname === "/brand") {
    return <BrandBoard />;
  }
  return <DocPilotApp />;
}
