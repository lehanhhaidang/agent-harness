import { ProvidersPage } from "@/features/providers";
import { SetupAgentSettings } from "@/features/setup-agent";

export default function Providers() {
  return (
    <>
      <ProvidersPage />
      <div className="mt-6">
        <SetupAgentSettings />
      </div>
    </>
  );
}
