import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, formatApiErrorDetail, streamChat } from "@/lib/api";

describe("api", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses the same-origin API path by default", async () => {
    const request = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ initialized: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", request);

    await api("/auth/status");

    expect(request).toHaveBeenCalledWith(
      "/api/v1/auth/status",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("formats FastAPI validation errors into readable field messages", () => {
    expect(
      formatApiErrorDetail([
        { loc: ["body", "email"], msg: "value is not a valid email address" },
        {
          loc: ["body", "password"],
          msg: "String should have at least 12 characters",
        },
      ]),
    ).toBe(
      "email: value is not a valid email address；password: String should have at least 12 characters",
    );
  });

  it("throws a readable ApiError for a 422 response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [{ loc: ["body", "email"], msg: "invalid email" }],
          }),
          { status: 422, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );

    await expect(api("/auth/login")).rejects.toEqual(
      new ApiError(422, "email: invalid email"),
    );
  });

  it("surfaces an error event from a chat stream", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response('event: error\ndata: {"message":"模型服务不可用"}\n\n', {
            status: 200,
            headers: { "Content-Type": "text/event-stream" },
          }),
        ),
    );

    await expect(
      streamChat("app-1", "question", null, {
        onToken: vi.fn(),
        onCitations: vi.fn(),
        onDone: vi.fn(),
      }),
    ).rejects.toEqual(new ApiError(500, "模型服务不可用"));
  });
});
