/* Modal-based auth + profile flow (beginner-friendly, no frameworks) */

(function () {
  function $(id) { return document.getElementById(id); }

  var authOverlay = $('authOverlay');
  var profileOverlay = $('profileOverlay');

  var openAuthModalBtn = $('openAuthModalBtn');
  var closeAuthModalBtn = $('closeAuthModalBtn');
  var closeProfileModalBtn = $('closeProfileModalBtn');

  var tabLogin = $('tabLogin');
  var tabSignup = $('tabSignup');
  var tabSlider = $('authTabSlider');
  var authForms = $('authForms');

  var authError = $('authError');
  var authSuccess = $('authSuccess');
  var profileError = $('profileError');
  var profileSuccess = $('profileSuccess');

  var loginForm = $('loginForm');
  var signupForm = $('signupForm');
  var profileForm = $('profileForm');

  var loginSubmitBtn = $('loginSubmitBtn');
  var signupSubmitBtn = $('signupSubmitBtn');
  var profileSubmitBtn = $('profileSubmitBtn');

  var signupName = $('signupName');
  var signupRole = $('signupRole');

  var profileName = $('profileName');
  var profilePhone = $('profilePhone');
  var profileAddress = $('profileAddress');
  var profileAddressLabel = $('profileAddressLabel');
  var doctorLocationFields = $('doctorLocationFields');
  var profileLatitude = $('profileLatitude');
  var profileLongitude = $('profileLongitude');
  var profileUseLocationBtn = $('profileUseLocationBtn');
  var profileGeoStatus = $('profileGeoStatus');

  var currentSignupRole = 'user';

  function show(el) { if (el) el.style.display = 'block'; }
  function hide(el) { if (el) el.style.display = 'none'; }
  function setText(el, txt) { if (el) el.textContent = txt || ''; }

  function setAuthMessage(type, msg) {
    if (!authError || !authSuccess) return;
    hide(authError); hide(authSuccess);
    if (!msg) return;
    if (type === 'error') { setText(authError, msg); show(authError); }
    if (type === 'success') { setText(authSuccess, msg); show(authSuccess); }
  }

  function setProfileMessage(type, msg) {
    if (!profileError || !profileSuccess) return;
    hide(profileError); hide(profileSuccess);
    if (!msg) return;
    if (type === 'error') { setText(profileError, msg); show(profileError); }
    if (type === 'success') { setText(profileSuccess, msg); show(profileSuccess); }
  }

  function openOverlay(overlay) {
    if (!overlay) return;
    overlay.classList.add('is-open');
    overlay.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
  }

  function closeOverlay(overlay) {
    if (!overlay) return;
    overlay.classList.remove('is-open');
    overlay.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
  }

  function setActiveTab(which) {
    if (!tabLogin || !tabSignup || !authForms || !tabSlider) return;
    var isSignup = which === 'signup';
    tabLogin.classList.toggle('is-active', !isSignup);
    tabSignup.classList.toggle('is-active', isSignup);
    tabLogin.setAttribute('aria-selected', String(!isSignup));
    tabSignup.setAttribute('aria-selected', String(isSignup));
    authForms.classList.toggle('is-signup', isSignup);
    tabSlider.style.transform = isSignup ? 'translateX(calc(100% + 6px))' : 'translateX(0)';
    setAuthMessage(null, '');
  }

  function configureProfileModalForRole(role) {
    currentSignupRole = role || 'user';
    var isDoctor = currentSignupRole === 'doctor';
    if (doctorLocationFields) doctorLocationFields.style.display = isDoctor ? 'block' : 'none';
    if (profileAddressLabel) profileAddressLabel.textContent = isDoctor ? 'Clinic Address' : 'General Address (optional)';
    if (profileAddress) profileAddress.placeholder = isDoctor ? 'Clinic address' : 'Optional';
    setProfileMessage(null, '');
  }

  async function postJSON(url, body) {
    var resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
    var data = await resp.json().catch(function () { return {}; });
    if (!resp.ok || !data || data.ok === false) {
      var msg = (data && data.error) ? data.error : ('Request failed (' + resp.status + ')');
      throw new Error(msg);
    }
    return data;
  }

  function getCurrentPosition() {
    return new Promise(function (resolve, reject) {
      if (!navigator.geolocation) {
        reject(new Error('Geolocation is not supported by this browser.'));
        return;
      }
      navigator.geolocation.getCurrentPosition(
        function (pos) { resolve(pos); },
        function (err) {
          if (err && err.code === err.PERMISSION_DENIED) {
            reject(new Error('Location permission denied.'));
          } else {
            reject(new Error('Unable to fetch location.'));
          }
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
      );
    });
  }

  if (openAuthModalBtn) {
    openAuthModalBtn.addEventListener('click', function () {
      setAuthMessage(null, '');
      setActiveTab('login');
      openOverlay(authOverlay);
      var emailInput = $('loginEmail');
      if (emailInput) emailInput.focus();
    });
  }

  if (closeAuthModalBtn) closeAuthModalBtn.addEventListener('click', function () { closeOverlay(authOverlay); });
  if (closeProfileModalBtn) closeProfileModalBtn.addEventListener('click', function () { closeOverlay(profileOverlay); });

  if (authOverlay) {
    authOverlay.addEventListener('click', function (e) {
      if (e.target === authOverlay) closeOverlay(authOverlay);
    });
  }
  if (profileOverlay) {
    profileOverlay.addEventListener('click', function (e) {
      if (e.target === profileOverlay) closeOverlay(profileOverlay);
    });
  }

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      closeOverlay(authOverlay);
      closeOverlay(profileOverlay);
    }
  });

  if (tabLogin) tabLogin.addEventListener('click', function () { setActiveTab('login'); });
  if (tabSignup) tabSignup.addEventListener('click', function () { setActiveTab('signup'); });

  if (signupRole) {
    signupRole.addEventListener('change', function () {
      currentSignupRole = signupRole.value || 'user';
    });
  }

  if (loginForm) {
    loginForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      setAuthMessage(null, '');

      var email = ($('loginEmail') && $('loginEmail').value) || '';
      var password = ($('loginPassword') && $('loginPassword').value) || '';

      try {
        if (loginSubmitBtn) {
          loginSubmitBtn.disabled = true;
          loginSubmitBtn.textContent = 'Logging in...';
        }
        var data = await postJSON('/api/login', { email: email, password: password });
        setAuthMessage('success', 'Login successful. Redirecting...');
        if (data && data.needs_profile) {
          closeOverlay(authOverlay);
          configureProfileModalForRole(data.role);
          openOverlay(profileOverlay);
        } else {
          window.location.reload();
        }
      } catch (err) {
        setAuthMessage('error', err && err.message ? err.message : 'Login failed.');
      } finally {
        if (loginSubmitBtn) {
          loginSubmitBtn.disabled = false;
          loginSubmitBtn.textContent = 'Login';
        }
      }
    });
  }

  if (signupForm) {
    signupForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      setAuthMessage(null, '');

      var name = (signupName && signupName.value) || '';
      var email = ($('signupEmail') && $('signupEmail').value) || '';
      var password = ($('signupPassword') && $('signupPassword').value) || '';
      var role = (signupRole && signupRole.value) || 'user';

      try {
        if (signupSubmitBtn) {
          signupSubmitBtn.disabled = true;
          signupSubmitBtn.textContent = 'Creating...';
        }
        var data = await postJSON('/api/signup', { name: name, email: email, password: password, role: role });
        setAuthMessage('success', 'Account created. Please complete your public profile.');

        closeOverlay(authOverlay);
        configureProfileModalForRole(data.role || role);
        if (profileName) profileName.value = name;
        openOverlay(profileOverlay);
      } catch (err) {
        setAuthMessage('error', err && err.message ? err.message : 'Signup failed.');
      } finally {
        if (signupSubmitBtn) {
          signupSubmitBtn.disabled = false;
          signupSubmitBtn.textContent = 'Create account';
        }
      }
    });
  }

  if (profileUseLocationBtn) {
    profileUseLocationBtn.addEventListener('click', async function () {
      try {
        setText(profileGeoStatus, 'Requesting location...');
        var pos = await getCurrentPosition();
        var coords = pos && pos.coords ? pos.coords : {};
        if (profileLatitude && typeof coords.latitude === 'number') profileLatitude.value = coords.latitude;
        if (profileLongitude && typeof coords.longitude === 'number') profileLongitude.value = coords.longitude;
        setText(profileGeoStatus, 'Location captured.');
      } catch (err) {
        setText(profileGeoStatus, err && err.message ? err.message : 'Could not fetch location.');
      }
    });
  }

  if (profileForm) {
    profileForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      setProfileMessage(null, '');

      var payload = {
        name: (profileName && profileName.value) || '',
        phone: (profilePhone && profilePhone.value) || '',
        address: (profileAddress && profileAddress.value) || ''
      };
      if (currentSignupRole === 'doctor') {
        payload.latitude = (profileLatitude && profileLatitude.value) || '';
        payload.longitude = (profileLongitude && profileLongitude.value) || '';
      }

      try {
        if (profileSubmitBtn) {
          profileSubmitBtn.disabled = true;
          profileSubmitBtn.textContent = 'Saving...';
        }
        await postJSON('/api/public-profile', payload);
        setProfileMessage('success', 'Saved. Redirecting...');
        setTimeout(function () { window.location.reload(); }, 400);
      } catch (err) {
        setProfileMessage('error', err && err.message ? err.message : 'Save failed.');
      } finally {
        if (profileSubmitBtn) {
          profileSubmitBtn.disabled = false;
          profileSubmitBtn.textContent = 'Save public profile';
        }
      }
    });
  }

  // Initialize default tab slider
  setActiveTab('login');
})();

