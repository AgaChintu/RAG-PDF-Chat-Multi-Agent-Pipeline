import { Toaster as SonnerToaster } from "sonner";

export function Toaster() {
  return (
    <SonnerToaster
      position="bottom-right"
      theme="light"
      richColors
      closeButton
      expand={false}
      toastOptions={{
        classNames: {
          toast:
            "group border border-[#D1D5DB] bg-white text-[#111827] shadow-lg",
          title: "text-base font-semibold text-[#111827]",
          description: "text-sm text-[#374151]",
        },
      }}
    />
  );
}
