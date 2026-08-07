import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthScreen } from "./auth-screen";

describe("AuthScreen", () => {
  it("shows bootstrap fields before the platform is initialized", () => {
    render(<AuthScreen initialized={false} onAuthenticated={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "初始化平台" })).toBeInTheDocument();
    expect(screen.getByLabelText("组织名称")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /创建工作区/ })).toBeEnabled();
  });

  it("shows only login fields for an initialized platform", () => {
    render(<AuthScreen initialized onAuthenticated={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "登录工作区" })).toBeInTheDocument();
    expect(screen.queryByLabelText("组织名称")).not.toBeInTheDocument();
  });
});

