import { AppHeader } from "@/components/layout/AppHeader";
import { SessionProvider } from "@/components/layout/SessionProvider";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <SessionProvider>
      <AppHeader />
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">
        {children}
      </main>
    </SessionProvider>
  );
}
