import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";

import { Workspace } from "./workspace";

vi.mock("@/lib/api", () => ({
  api: vi.fn(),
  streamChat: vi.fn(),
}));

const principal = {
  user_id: "user-1",
  tenant_id: "tenant-1",
  email: "owner@example.com",
  display_name: "Workspace Owner",
  role: "owner" as const,
  tenants: [
    {
      id: "tenant-1",
      name: "Example Team",
      slug: "example-team",
      role: "owner" as const,
    },
  ],
};

describe("Workspace", () => {
  beforeEach(() => {
    vi.mocked(api).mockImplementation(async () => [] as never);
  });

  it("guides an empty tenant to the first configuration step", async () => {
    render(<Workspace principal={principal} onPrincipalChange={vi.fn()} />);

    expect(
      await screen.findByRole("heading", { name: "下一步：准备索引配置" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /配置模型与向量库/ }));

    expect(
      await screen.findByRole("heading", { name: "添加模型服务" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /模型服务/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("exposes the tenant control plane", async () => {
    render(<Workspace principal={principal} onPrincipalChange={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "组织与权限" }));

    expect(
      await screen.findByRole("heading", { name: "组织与权限工作台" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /成员与角色/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /知识库授权/ })).toBeInTheDocument();
  });
});
