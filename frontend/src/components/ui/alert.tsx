import * as React from "react";
import { cn } from "@/lib/utils";

function Alert({ className, variant = "default", ...props }: React.ComponentProps<"div"> & { variant?: "default" | "destructive" | "warning" }) {
  return (
    <div
      role={variant === "destructive" ? "alert" : "status"}
      className={cn(
        "w-full rounded-md border bg-card px-4 py-3 text-sm",
        variant === "destructive" && "border-destructive/40 text-destructive",
        variant === "warning" && "border-warning/40 text-warning",
        className,
      )}
      {...props}
    />
  );
}

export { Alert };
