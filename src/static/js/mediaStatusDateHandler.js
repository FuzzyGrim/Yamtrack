// Guard against re-registering when this script re-runs after an HTMX body swap.
if (!window.__mediaFormRegistered) {
  window.__mediaFormRegistered = true;
  document.addEventListener("alpine:init", () => {
  Alpine.data("mediaForm", () => ({
    autoFilled: {
      start_date: false,
      end_date: false,
    },
    // Track original values to detect intentionally empty dates
    original: {
      status: null,
      start_date: null,
      end_date: null,
    },

    init() {
      // Alpine calls init() on its own and again through the form's
      // x-init="init", so only set the form up once
      if (this.$el.dataset.mediaFormReady) {
        return;
      }
      this.$el.dataset.mediaFormReady = "true";

      const statusField = this.$el.querySelector('[name="status"]');
      const endDateField = this.$el.querySelector('[name="end_date"]');
      const startDateField = this.$el.querySelector('[name="start_date"]');
      const instanceIdField = this.$el.querySelector('[name="instance_id"]');

      // Check if this is a new form (no instance_id) vs editing existing record
      const isNewForm = !instanceIdField || !instanceIdField.value;

      // Store original values for edit forms
      if (!isNewForm) {
        this.original.status = statusField?.value || null;
        this.original.start_date = startDateField?.value || null;
        this.original.end_date = endDateField?.value || null;
      }
      this.syncOptionalDateField(startDateField);
      this.syncOptionalDateField(endDateField);

      // Movies list only their short choices plus "More…", which brings back
      // every status. A status outside the short choices shows the full list.
      const moreValue = "__more";
      const shortChoices = statusField?.dataset.shortChoices?.split(",");
      const allStatusOptions = statusField ? Array.from(statusField.options) : [];
      let lastStatus = statusField?.value;
      if (shortChoices && shortChoices.includes(statusField.value)) {
        allStatusOptions
          .filter((option) => !shortChoices.includes(option.value))
          .forEach((option) => option.remove());
        statusField.add(new Option(statusField.dataset.moreLabel, moreValue));
      }

      // Initial load handling - only auto-fill for new forms
      // For existing records, respect the saved values (even if empty)
      if (
        isNewForm &&
        statusField &&
        statusField.value === "Completed" &&
        endDateField &&
        !endDateField.value
      ) {
        this.setDateFieldValue(endDateField, this.getCurrentDateTime(endDateField));
        this.autoFilled.end_date = true;
      } else if (
        isNewForm &&
        statusField &&
        statusField.value === "In progress" &&
        startDateField &&
        !startDateField.value
      ) {
        this.setDateFieldValue(
          startDateField,
          this.getCurrentDateTime(startDateField),
        );
        this.autoFilled.start_date = true;
      }

      // Status change handler
      if (statusField) {
        statusField.addEventListener("change", (e) => {
          const status = e.target.value;

          // "More…" only expands the list, so the dates stay as they were
          if (status === moreValue) {
            statusField.replaceChildren(...allStatusOptions);
            statusField.value = lastStatus;
            return;
          }
          lastStatus = status;

          // Clear previously auto-filled fields when status changes
          if (this.autoFilled.start_date && startDateField) {
            this.setDateFieldValue(startDateField, "");
            this.autoFilled.start_date = false;
          }
          if (this.autoFilled.end_date && endDateField) {
            this.setDateFieldValue(endDateField, "");
            this.autoFilled.end_date = false;
          }

          // For edit forms: don't auto-fill if returning to original status
          // where the date was intentionally left empty
          const isReturningToOriginalCompleted =
            status === "Completed" &&
            this.original.status === "Completed" &&
            this.original.end_date === null;

          const isReturningToOriginalInProgress =
            status === "In progress" &&
            this.original.status === "In progress" &&
            this.original.start_date === null;

          // Set new dates based on new status
          if (
            status === "Completed" &&
            endDateField &&
            !endDateField.value &&
            !isReturningToOriginalCompleted
          ) {
            this.setDateFieldValue(
              endDateField,
              this.getCurrentDateTime(endDateField),
            );
            this.autoFilled.end_date = true;
          } else if (
            status === "In progress" &&
            startDateField &&
            !startDateField.value &&
            !isReturningToOriginalInProgress
          ) {
            this.setDateFieldValue(
              startDateField,
              this.getCurrentDateTime(startDateField),
            );
            this.autoFilled.start_date = true;
          }

          this.syncOptionalDateField(startDateField);
          this.syncOptionalDateField(endDateField);
        });
      }
    },

    setDateFieldValue(field, value) {
      if (!field) {
        return;
      }

      field.value = value;
      this.syncOptionalDateField(field);

      // WebKit can keep stale validity state after scripted datetime changes.
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new Event("change", { bubbles: true }));
    },

    syncOptionalDateField(field) {
      if (!field) {
        return;
      }

      field.required = false;
      field.removeAttribute("required");
      field.setCustomValidity("");

      const value = field.value;
      field.defaultValue = "";
      field.value = value;
    },

    getCurrentDateTime(field) {
      const now = new Date();
      const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);

      if (field.type === "datetime-local") {
        return local.toISOString().slice(0, 16);
      }

      // "date" type and fallback both use the local date.
      return local.toISOString().slice(0, 10);
    },
  }));
  });
}
