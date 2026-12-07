import { SignInPage } from "@/features/session";

export default async function SignIn({
  searchParams,
}: {
  searchParams: Promise<{ next?: string }>;
}) {
  const { next } = await searchParams;
  return <SignInPage nextPath={next} />;
}
