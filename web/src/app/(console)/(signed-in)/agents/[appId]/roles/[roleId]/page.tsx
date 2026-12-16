import { RolePage } from "@/features/roles";

export default async function Role({
  params,
}: {
  params: Promise<{ appId: string; roleId: string }>;
}) {
  const { appId, roleId } = await params;
  return <RolePage appId={appId} roleId={roleId} />;
}
