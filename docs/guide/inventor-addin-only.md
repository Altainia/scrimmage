# The Inventor add-in without Scrimmage

For students who do CAD in Autodesk Inventor (2025 or newer) but don't have Scrimmage on their computer. The add-in
puts an **Export for Scrimmage** button in Inventor. It writes your assembly's export into the team's CAD folder,
where a teammate with Scrimmage opens it. You don't need Python, Scrimmage or an administrator. If you do have
Scrimmage, install the add-in with the Scrimmage installer's **Inventor add-in** box instead
([the Inventor add-in](inventor.md#install)).

1. **Get the installer.** Your team's Scrimmage person sends you `ScrimmageInventorSetup.exe`. With the Windows
   installer it is in `%LOCALAPPDATA%\Programs\Scrimmage\app\inventor\dist\`; in a Scrimmage checkout, in
   `inventor\dist\`. Save it anywhere, for example in Downloads.
2. **Run it.** Windows warns "Windows protected your PC", because the installer isn't signed. Click **More info**,
   then **Run anyway**. You only see this the first time.
3. **Pick the CAD folder.** Under **CAD folder**, press **Browse...** and choose the shared or synced folder your
   team's CAD is in (for example the team's Google Drive or OneDrive folder). Then press **Install**. If the window
   says "Close Inventor first", close Inventor and press **Try again**.
4. **Restart Inventor.** The first time it loads the add-in, Inventor asks you to approve it, because it isn't signed.
   That is expected: allow it.
5. **Export.** Open your mechanism's assembly (`.iam`) and press **Export for Scrimmage** on the **Assemble** tab, in
   the **Scrimmage** panel. It says **Exported to** and the folder. Tell your teammate it's there.

To change the CAD folder later, press **Scrimmage settings** in the same panel. To update the add-in, run a newer
installer and press **Update**. Your CAD folder is kept. To remove it, use Windows' **Settings > Apps**, find
**Scrimmage for Inventor** and click **Uninstall**, or run the installer and press **Remove**. Removing it keeps the
CAD folder setting.

Where exports go, and what happens when the CAD folder's drive isn't there, is in
[Where the files go](inventor.md#where-the-files-go).
