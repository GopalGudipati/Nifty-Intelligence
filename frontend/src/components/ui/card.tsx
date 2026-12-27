import * as React from "react";
import { cn } from "@/lib/utils";

const Card = ({ className, ...props }: React.ComponentProps<"section">) => (
  <section className={cn("flex min-w-0 flex-col gap-4 rounded-lg border bg-card py-5 text-card-foreground", className)} {...props} />
);
const CardHeader = ({ className, ...props }: React.ComponentProps<"div">) => (
  <div className={cn("flex flex-col gap-1 px-5", className)} {...props} />
);
const CardTitle = ({ className, ...props }: React.ComponentProps<"h2">) => (
  <h2 className={cn("text-base leading-tight font-semibold", className)} {...props} />
);
const CardDescription = ({ className, ...props }: React.ComponentProps<"p">) => (
  <p className={cn("text-sm text-muted-foreground", className)} {...props} />
);
const CardContent = ({ className, ...props }: React.ComponentProps<"div">) => (
  <div className={cn("min-w-0 px-5", className)} {...props} />
);

export { Card, CardContent, CardDescription, CardHeader, CardTitle };
