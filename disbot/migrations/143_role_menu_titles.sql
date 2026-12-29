-- Keep the menu name for management even when both public headings are hidden.
ALTER TABLE role_menus
    ADD COLUMN IF NOT EXISTS hide_title BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS hide_banner_title BOOLEAN NOT NULL DEFAULT FALSE;
