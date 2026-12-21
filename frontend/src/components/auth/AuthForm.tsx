"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import { ApiError } from "@/lib/api";
import {
  login,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  register,
  safeRedirectPath,
  validateCredentials,
  type FieldErrors,
} from "@/lib/auth";

type Mode = "login" | "register";

const COPY: Record<
  Mode,
  { title: string; submit: string; switchText: string; switchLink: string; switchHref: string }
> = {
  login: {
    title: "Sign in to CircularLens",
    submit: "Sign in",
    switchText: "New to CircularLens?",
    switchLink: "Create an account",
    switchHref: "/register",
  },
  register: {
    title: "Create your account",
    submit: "Create account",
    switchText: "Already have an account?",
    switchLink: "Sign in",
    switchHref: "/login",
  },
};

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const copy = COPY[mode];

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const errors = validateCredentials({ email, password }, mode);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setSubmitting(true);
    try {
      const submit = mode === "login" ? login : register;
      await submit({ email: email.trim(), password });
      router.replace(safeRedirectPath(searchParams.get("next")));
      router.refresh();
    } catch (error) {
      if (error instanceof ApiError) {
        setFieldErrors(error.fieldErrors as FieldErrors);
        setFormError(error.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
      setSubmitting(false);
    }
  }

  return (
    <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-8 shadow-sm">
      <h1 className="text-xl font-semibold text-slate-900">{copy.title}</h1>
      <form
        noValidate
        onSubmit={handleSubmit}
        className="mt-6 flex flex-col gap-4"
        aria-label={copy.title}
      >
        {formError && <Alert>{formError}</Alert>}
        <TextField
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={fieldErrors.email}
          required
        />
        <TextField
          label="Password"
          type="password"
          name="password"
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={fieldErrors.password}
          hint={
            mode === "register"
              ? `${PASSWORD_MIN_LENGTH} to ${PASSWORD_MAX_LENGTH} characters.`
              : undefined
          }
          maxLength={PASSWORD_MAX_LENGTH}
          required
        />
        <Button type="submit" loading={submitting} className="mt-2 w-full">
          {copy.submit}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-600">
        {copy.switchText}{" "}
        <Link href={copy.switchHref} className="font-medium text-brand-700 hover:underline">
          {copy.switchLink}
        </Link>
      </p>
    </div>
  );
}
