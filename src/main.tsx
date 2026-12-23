import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import "./index.css"
import App from "./App.tsx"
import { DotrysProvider } from "@/components/dotrys-provider.tsx"
import { ThemeProvider } from "@/components/theme-provider.tsx"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider defaultTheme="system">
      <DotrysProvider>
        <App />
      </DotrysProvider>
    </ThemeProvider>
  </StrictMode>
)
