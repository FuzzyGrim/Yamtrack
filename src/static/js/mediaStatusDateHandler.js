// Guard against re-registering when this script re-runs after an HTMX body swap.
if (!window.__mediaFormRegistered) {
  window.__mediaFormRegistered = true;
  document.addEventListener("alpine:init", () => {
  Alpine.data("mediaForm", () => ({
    autoFilled: {
      start_date: false,
      end_date: false,
    },
    init() {
      const statusField = this.$el.querySelector('[name="status"]');
      const endDateField = this.$el.querySelector('[name="end_date"]');
      const startDateField = this.$el.querySelector('[name="start_date"]');

      this.syncOptionalDateField(startDateField);
      this.syncOptionalDateField(endDateField);

      // Nothing is dated unless you say it happened today.
      const today = this.$el.querySelector('[name="watched_today"]');
      const apply = () => {
        if (this.autoFilled.start_date) {
          this.setDateFieldValue(startDateField, "");
          this.autoFilled.start_date = false;
        }
        if (this.autoFilled.end_date) {
          this.setDateFieldValue(endDateField, "");
          this.autoFilled.end_date = false;
        }
        if (today?.checked) {
          const name = statusField?.value === "In progress" ? "start_date" : "end_date";
          const field = name === "start_date" ? startDateField : endDateField;
          if (field && !field.value) {
            this.setDateFieldValue(field, this.getCurrentDateTime(field));
            this.autoFilled[name] = true;
          }
        }
        this.syncOptionalDateField(startDateField);
        this.syncOptionalDateField(endDateField);
      };
      today?.addEventListener("change", apply);
      statusField?.addEventListener("change", apply);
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
