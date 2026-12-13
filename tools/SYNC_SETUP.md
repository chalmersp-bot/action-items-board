# Notion and board sync: setup

`tools/notion_board_sync.py` runs on GitHub's servers on a schedule (`.github/workflows/notion-board-sync.yml`):

- **Notion to board**, daily about 5:10 AM Mountain: adds new open Notion action items to the board and ticks "On Board" in Notion. It never changes or deletes a board task.
- **Board to Notion**, daily about 10:20 PM Mountain: marks Notion tasks Done when they are completed on the board. It never writes to the board.

It needs two keys, saved as repository secrets. Until both are set, scheduled runs skip themselves quietly.

## 1. Notion key

1. Open https://www.notion.so/profile/integrations and click **New integration**.
2. Name it `Action Items Board sync`, choose your workspace, type **Internal**, and save.
3. Under **Capabilities**, keep *Read content* and *Update content* (nothing else is needed). Copy the **Internal Integration Secret**.
4. Open the **Action Items** database in Notion, click **•••** (top right) → **Connections** → add **Action Items Board sync**.

## 2. Supabase key

In the Supabase dashboard for the board project (`lhholquyjzvikancakzq`): **Project Settings → API Keys**, and copy the **secret** key (`sb_secret_…`, or the legacy `service_role` key). Keep it private: it bypasses the board's access rules.

## 3. Save both in GitHub

In this repository: **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
| --- | --- |
| `NOTION_TOKEN` | the Notion secret from step 1 |
| `SUPABASE_SERVICE_ROLE_KEY` | the Supabase key from step 2 |

## 4. Test

**Actions** tab → **Notion and board sync** → **Run workflow**. Leave *Dry run* ticked: it reads everything, changes nothing, and lists what it would do on the run's summary page. Run again with *Dry run* unticked to do it for real.

GitHub emails the repository owner if a run fails.

## Tests

```
python3 -m unittest tools/test_notion_board_sync.py
```
