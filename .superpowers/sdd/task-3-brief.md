### Task 3: Add shared upload-settings UI and order serialization

**Files:**
- Modify: `frontend/src/lib/order_actions.ts`
- Modify: `frontend/src/features/orders/components/CutSettingsModal.tsx`
- Modify: `frontend/src/lib/i18n.tsx`
- Modify: `frontend/src/app/orders/page.tsx` where its modal defaults or props require the new field
- Modify: `frontend/src/app/standard-cabinets/page.tsx` where its modal defaults or props require the new field

**Interfaces:**
- `CabinetStructure = "v1" | "v2"`.
- `UploadSettings` includes `cabinetStructure: CabinetStructure` defaulting to `"v2"`.
- `submitOrder` sends `cabinet_structure` and retains current cut algorithm/start/trim fields.

- [ ] **Step 1: Add a small exported `normalizeCabinetStructure`/default-settings helper** and write a Node-compatible regression script at `frontend/scripts/test-cabinet-structure-settings.mjs` that asserts missing values normalize to v2, v1 is preserved, and the submit payload key is `cabinet_structure`.
- [ ] **Step 2: Run `node frontend/scripts/test-cabinet-structure-settings.mjs`** and confirm it fails before implementation.
- [ ] **Step 3: Implement the type/default/payload changes** in `order_actions.ts` and add a segmented structure selector to the shared modal with accessible pressed states.
- [ ] **Step 4: Add English, Chinese, and Spanish translations** for the label and both structure descriptions; use `useLanguage()` like neighboring settings text.
- [ ] **Step 5: Re-run the Node regression script, `npm run lint`, and `npm run build` from `frontend/`; expect exit 0.
- [ ] **Step 6: Commit** `git add frontend/src/lib/order_actions.ts frontend/src/features/orders/components/CutSettingsModal.tsx frontend/src/lib/i18n.tsx frontend/src/app/orders/page.tsx frontend/src/app/standard-cabinets/page.tsx frontend/scripts/test-cabinet-structure-settings.mjs && git commit -m "feat: add cabinet structure upload setting"`.

