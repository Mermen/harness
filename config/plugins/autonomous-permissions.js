import { createOpencodeClient } from "@opencode-ai/sdk/v2";

const autonomousAgent = "engineering/autonomous-orchestrator";

export async function AutonomousPermissions({ client, directory }) {
  // The headless runner already handles permission replies.
  if (process.env.HARNESS_TASK_RUN === "1") return {};

  // Reuse the injected transport and credentials. The v2 reply API accepts feedback.
  const sdk = createOpencodeClient({ ...client._client.getConfig(), directory });
  return {
    async event({ event }) {
      if (event.type !== "permission.asked") return;
      const request = event.properties;
      try {
        let sessionID = request.sessionID;
        while (sessionID) {
          const { data: session } = await sdk.session.get({ sessionID }, { throwOnError: true });
          if (!session.parentID) {
            if (session.agent === autonomousAgent) {
              await sdk.permission.reply({
                requestID: request.id,
                reply: "reject",
                message: "Approval is unavailable in autonomous mode. Continue with a permitted alternative or complete independent work.",
              }, { throwOnError: true });
            }
            return;
          }
          sessionID = session.parentID;
        }
      } catch (error) {
        if (error?.name === "NotFoundError") return; // The request may already have been answered.
        console.error("Could not handle autonomous permission request:", error);
      }
    },
  };
}
