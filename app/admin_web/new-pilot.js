(() => {
  "use strict";

  const Admin = window.WhatzabiAdmin;

  if (!Admin || !Admin.getToken()) {
    window.location.href = "/admin/login";
    return;
  }

  const form = document.getElementById("new-pilot-form");
  const submitButton = document.getElementById("create-pilot-submit");
  const errorBox = document.getElementById("new-pilot-error");
  const successBox = document.getElementById("new-pilot-success");
  const resultSection = document.getElementById("invitation-result");
  const createdMerchantName = document.getElementById(
    "created-merchant-name"
  );


  let pendingInvitationUrl = "";
  let pendingInvitationPhone = "";
  let pendingMerchantName = "";

  const shareActions = document.getElementById(
    "invitation-share-actions"
  );
  const shareMessage = document.getElementById(
    "invitation-share-message"
  );
  const whatsappButton = document.getElementById(
    "send-invitation-whatsapp"
  );
  const copyButton = document.getElementById(
    "copy-invitation-link"
  );

  function prepareInvitationShare(data, payload) {
    const token = data?.activation?.token;

    if (typeof token !== "string" || token.length < 20) {
      shareActions.hidden = true;
      shareMessage.textContent =
        "Invitation créée, mais lien indisponible. " +
        "Utilisez la réinvitation depuis la fiche pilote.";
      return;
    }

    const phone = String(payload.whatsapp_number || "")
      .replace(/[^0-9]/g, "");

    if (phone.length < 8 || phone.length > 15) {
      shareActions.hidden = true;
      shareMessage.textContent =
        "Numéro international invalide pour WhatsApp.";
      return;
    }

    pendingInvitationUrl =
      `${window.location.origin}/auth/activation` +
      `#token=${encodeURIComponent(token)}`;

    pendingInvitationPhone = phone;
    pendingMerchantName = String(
      data?.pilot?.merchant_name || payload.merchant_name || "votre commerce"
    );

    shareActions.hidden = false;
    shareMessage.textContent =
      "Invitation prête. Aucun message WhatsApp n'a encore été envoyé.";
  }

  whatsappButton?.addEventListener("click", () => {
    if (!pendingInvitationUrl || !pendingInvitationPhone) return;

    const message =
      `Bonjour, bienvenue sur Whatzabi !\n\n` +
      `Votre espace ${pendingMerchantName} est prêt.\n` +
      `Activez votre compte avec ce lien personnel :\n` +
      `${pendingInvitationUrl}\n\n` +
      `Ce lien est confidentiel et à usage unique.`;

    const url =
      `https://wa.me/${pendingInvitationPhone}` +
      `?text=${encodeURIComponent(message)}`;

    window.open(url, "_blank", "noopener,noreferrer");

    shareMessage.textContent =
      "WhatsApp ouvert. Appuyez sur Envoyer pour transmettre l'invitation.";
  });

  copyButton?.addEventListener("click", async () => {
    if (!pendingInvitationUrl) return;

    try {
      await navigator.clipboard.writeText(pendingInvitationUrl);
      shareMessage.textContent = "Lien copié. À transmettre au commerçant.";
    } catch {
      shareMessage.textContent =
        "Copie impossible. Utilisez le bouton WhatsApp.";
    }
  });

  function hideMessages() {
    errorBox.hidden = true;
    successBox.hidden = true;
    errorBox.textContent = "";
    successBox.textContent = "";
  }

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  function extractError(data, response) {
    const detail = data?.detail;

    if (typeof detail === "string") {
      return detail;
    }

    if (detail && typeof detail.message === "string") {
      return detail.message;
    }

    if (response.status === 409) {
      return "Ce numéro WhatsApp est déjà enregistré.";
    }

    if (response.status === 422) {
      return "Vérifiez les informations saisies.";
    }

    return "Impossible de créer l'accès pilote.";
  }

  const DIAL_BY_COUNTRY = {
    BJ: "229", DZ: "213", BF: "226", BI: "257", CM: "237", CF: "236",
    KM: "269", CG: "242", CI: "225", DJ: "253", GA: "241", GN: "224",
    GQ: "240", MG: "261", ML: "223", MA: "212", MU: "230", MR: "222",
    NE: "227", CD: "243", RW: "250", SN: "221", SC: "248", TD: "235",
    TG: "228", TN: "216", FR: "33",
  };
  const TRUNK_ZERO_DIALS = new Set(["33", "212", "213", "243", "250", "261"]);

  // Renvoie le numéro au format +indicatif…, ou "" s'il est inutilisable.
  function normalizePhone(value, country) {
    const raw = value.trim().replace(/[\s().-]/g, "");
    const dial = DIAL_BY_COUNTRY[country];
    let digits;
    if (/^\+\d+$/.test(raw)) digits = raw.slice(1);
    else if (/^00\d+$/.test(raw)) digits = raw.slice(2);
    else if (!/^\d+$/.test(raw) || !dial) return "";
    else if (raw.startsWith(dial) && raw.length >= dial.length + 8) digits = raw;
    else if (raw.length < 7) return "";
    else {
      digits = dial + (
        TRUNK_ZERO_DIALS.has(dial) && raw.startsWith("0") ? raw.slice(1) : raw
      );
    }
    return digits.length >= 8 && digits.length <= 15 ? `+${digits}` : "";
  }

  const phoneInput = document.getElementById("whatsapp-number");
  const countrySelect = document.getElementById("country-code");
  const phonePreview = document.getElementById("whatsapp-preview");

  function refreshPhone() {
    const dial = DIAL_BY_COUNTRY[countrySelect.value];
    phoneInput.placeholder =
      countrySelect.value === "BJ" ? "+229 01 97 00 00 00" : `+${dial} …`;
    const value = phoneInput.value.trim();
    const phone = normalizePhone(value, countrySelect.value);
    if (!value) {
      phonePreview.textContent =
        "L'indicatif du pays choisi sera ajouté s'il manque.";
    } else if (phone) {
      phonePreview.textContent = `L'invitation partira au ${phone}`;
    } else {
      phonePreview.textContent = "Ce numéro semble incomplet ou invalide.";
    }
  }

  phoneInput?.addEventListener("input", refreshPhone);
  countrySelect?.addEventListener("change", refreshPhone);
  refreshPhone();

  const CURRENCY_BY_COUNTRY = {
    BJ: "XOF",
    DZ: "DZD",
    BF: "XOF",
    BI: "BIF",
    CM: "XAF",
    CF: "XAF",
    KM: "KMF",
    CG: "XAF",
    CI: "XOF",
    DJ: "DJF",
    GA: "XAF",
    GN: "GNF",
    GQ: "XAF",
    MG: "MGA",
    ML: "XOF",
    MA: "MAD",
    MU: "MUR",
    MR: "MRU",
    NE: "XOF",
    CD: "CDF",
    RW: "RWF",
    SN: "XOF",
    SC: "SCR",
    TD: "XAF",
    TG: "XOF",
    TN: "TND",
    FR: "EUR",
  };

  form?.querySelector("#country-code")?.addEventListener("change", (event) => {
    const currency = CURRENCY_BY_COUNTRY[event.target.value];
    const select = form.querySelector("#currency-code");
    if (currency && select) select.value = currency;
  });

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideMessages();

    const formData = new FormData(form);

    const payload = {
      merchant_name: String(
        formData.get("merchant_name") || ""
      ).trim(),

      owner_name: String(
        formData.get("owner_name") || ""
      ).trim(),

      whatsapp_number: normalizePhone(
        String(formData.get("whatsapp_number") || ""),
        String(formData.get("country_code") || "BJ")
      ),

      country_code: String(
        formData.get("country_code") || "BJ"
      ).toUpperCase(),

      currency_code: String(
        formData.get("currency_code") || "XOF"
      ).toUpperCase(),

      duration_days: Number(
        formData.get("duration_days") || 30
      ),

      invitation_hours: Number(
        formData.get("invitation_hours") || 48
      ),
    };

    if (!payload.whatsapp_number) {
      showError("Vérifiez le numéro WhatsApp : il semble incomplet ou invalide.");
      phoneInput.focus();
      return;
    }

    submitButton.disabled = true;
    submitButton.textContent = "Création en cours…";

    try {
      const response = await Admin.adminFetch(
        "/admin/pilots/invite",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        }
      );

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(extractError(data, response));
      }

      const pilot = data.pilot || {};

      prepareInvitationShare(data, payload);

      createdMerchantName.textContent =
        pilot.merchant_name || payload.merchant_name;

      successBox.textContent =
        "Accès pilote créé. Le commerçant est en attente d'activation.";
      successBox.hidden = false;

      form.hidden = true;
      resultSection.hidden = false;
    } catch (error) {
      showError(
        error instanceof Error
          ? error.message
          : "Impossible de créer l'accès pilote."
      );
    } finally {
      submitButton.disabled = false;
      submitButton.textContent = "Donner accès";
    }
  });
})();
