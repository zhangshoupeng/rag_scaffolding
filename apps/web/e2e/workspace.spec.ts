import { expect, test } from "@playwright/test";

test("runs the real tenant, knowledge base, app, and chat workflow", async ({
  page,
}) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "初始化平台" })).toBeVisible();
  await page.getByLabel("组织名称").fill("E2E Knowledge Team");
  await page.getByLabel("组织标识").fill("e2e-knowledge-team");
  await page.getByLabel("显示名称").fill("E2E Owner");
  await page.getByLabel("邮箱").fill("e2e-owner@example.com");
  await page.getByLabel("密码").fill("correct-horse-e2e-password");
  await page.getByRole("button", { name: "创建工作区" }).click();

  await expect(page.getByText("E2E Owner")).toBeVisible();
  await page
    .getByRole("button", { name: /知识库/ })
    .first()
    .click();

  const knowledgeForm = page.locator("form.create-panel");
  await expect(knowledgeForm).toBeVisible();
  await knowledgeForm.getByLabel("名称").fill("E2E Handbook");
  await knowledgeForm.getByLabel("描述").fill("Browser driven real API data");
  await knowledgeForm.getByRole("button", { name: "创建知识库" }).click();
  await expect(
    page.locator(".knowledge-list strong").filter({ hasText: "E2E Handbook" }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: /RAG 应用/ })
    .first()
    .click();
  await page.getByRole("button", { name: "新建应用" }).click();
  const appForm = page.locator("form.app-create-form");
  await appForm.getByLabel("应用名称").fill("E2E Assistant");
  await appForm.getByLabel("应用标识").fill("e2e-assistant");
  await appForm.getByRole("button", { name: "保存应用" }).click();
  await expect(
    page.getByRole("heading", { name: "E2E Assistant" }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: /问答调试/ })
    .first()
    .click();
  await page
    .getByPlaceholder("询问已摄取的企业知识…")
    .fill("系统是否使用真实接口？");
  await page.getByTitle("发送").click();
  await expect(page.locator(".message.assistant")).toContainText(
    "没有在已授权的知识库中找到足够证据",
  );

  const usageResponse = await page.request.get("/api/v1/usage");
  expect(usageResponse.ok()).toBe(true);
  expect(await usageResponse.json()).toMatchObject({
    usage: {
      members: 1,
      knowledge_bases: 1,
      documents: 0,
      rag_apps: 1,
      storage_bytes: 0,
    },
  });
});
