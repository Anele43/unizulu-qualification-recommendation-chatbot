"""
email_service.py
================
Sends the one-time code for a password reset.

TWO MODES, AND WHY
------------------
    CONSOLE mode is the default. With no SMTP_HOST in .env, the code is
    printed to the server terminal in a box you cannot miss. The entire
    password-reset flow can then be built, tested and demonstrated with no
    mail account, no app password and no internet connection.

    SMTP mode switches on the moment SMTP_HOST is filled in. Real email
    arrives in the learner's inbox.

Console mode is not a stub standing in for the real thing - it is the mode the
automated tests run in, and it is the mode to use if the wifi is unreliable on
the day of the demonstration. Nothing about the reset logic changes between
them; only where the code is delivered.

WHY THE FAILURE IS SWALLOWED
----------------------------
`send_reset_code` returns True or False and never raises. A mail server that
is refusing connections must not turn into a 500 error on the learner's
screen, and - more importantly - it must not change what the API says back.
The forgot-password endpoint gives the same answer whether the address exists
or not, so that nobody can use it to discover which learners are registered;
that only holds if a send failure is invisible too.
"""

import smtplib
from email.message import EmailMessage

from config import (
    OTP_MINUTES,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
)


def is_configured() -> bool:
    """Is there a mail server to send through?"""
    return bool(SMTP_HOST)


def describe_mode() -> str:
    """One line for the start-up log, so the mode is never a surprise."""
    if is_configured():
        return f"SMTP via {SMTP_HOST}:{SMTP_PORT} as {SMTP_USER or 'anonymous'}"

    return "console (no SMTP_HOST in .env - reset codes print to this terminal)"


# ===========================================================================
# What the learner reads
# ===========================================================================

def _plain_text(first_name: str, code: str) -> str:
    """The message body.

    Deliberately short. A password-reset email that reads like marketing gets
    skimmed, and the one thing that matters is the code.

    The "if this was not you" line matters: a learner who gets this email
    without asking for it has just been told that somebody knows their email
    address and is trying to get into their account.
    """
    return (
        f"Hi {first_name},\n\n"
        f"Your UNIZULU Course Chatbot password reset code is:\n\n"
        f"    {code}\n\n"
        f"Enter it on the reset page within {OTP_MINUTES} minutes. After that "
        f"it stops working and you will need to request a new one.\n\n"
        f"If you did not ask to reset your password, you can ignore this "
        f"email - your password has not changed. Nobody can use this code "
        f"without access to this inbox.\n\n"
        f"We will never ask you for this code. Do not send it to anyone.\n\n"
        f"UNIZULU Course Recommendation Chatbot\n"
        f"(An academic project for module 4CPS212, University of Zululand.)\n"
    )


def _html(first_name: str, code: str) -> str:
    """A tidier version for mail clients that render HTML.

    Table-based layout with inline styles, which looks dated and is correct:
    email clients strip <style> blocks and support almost no modern CSS, so
    this is what actually renders the same way in Gmail and Outlook.
    """
    spaced_code = " ".join(code)

    return f"""\
<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#F4F7F9;
             font-family:Segoe UI,Arial,sans-serif;color:#10242E">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="max-width:520px;margin:0 auto;background:#ffffff;
                border-radius:12px;overflow:hidden">
    <tr>
      <td style="background:#0B3348;padding:24px;text-align:center">
        <div style="color:#ffffff;font-size:15px;font-weight:700;
                    letter-spacing:2px;text-transform:uppercase">
          University of Zululand
        </div>
        <div style="color:#F5B335;font-size:13px;margin-top:4px">
          Course Recommendation Chatbot
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:32px 28px">
        <p style="margin:0 0 16px;font-size:16px">Hi {first_name},</p>
        <p style="margin:0 0 24px;font-size:15px;color:#3C4F5A">
          Here is your password reset code.
        </p>

        <div style="background:#F4F7F9;border:2px dashed #B4C4CD;
                    border-radius:12px;padding:20px;text-align:center;
                    margin-bottom:24px">
          <div style="font-size:32px;font-weight:700;letter-spacing:8px;
                      color:#0B3348;font-family:Consolas,monospace">
            {spaced_code}
          </div>
        </div>

        <p style="margin:0 0 16px;font-size:14px;color:#3C4F5A">
          Enter it on the reset page within <strong>{OTP_MINUTES} minutes</strong>.
          After that it stops working and you will need a new one.
        </p>

        <p style="margin:0 0 8px;font-size:13px;color:#6C828E">
          If you did not ask to reset your password you can ignore this email
          &mdash; your password has not changed.
        </p>
        <p style="margin:0;font-size:13px;color:#6C828E">
          We will never ask you for this code. Do not send it to anyone.
        </p>
      </td>
    </tr>
    <tr>
      <td style="background:#F4F7F9;padding:16px 28px;font-size:12px;
                 color:#6C828E;text-align:center">
        An academic project for module 4CPS212, University of Zululand.
      </td>
    </tr>
  </table>
</body>
</html>"""


# ===========================================================================
# Sending
# ===========================================================================

def _print_to_console(to_address: str, first_name: str, code: str) -> None:
    """Console mode: put the code where the developer can see it."""
    line = "=" * 64

    print("\n" + line)
    print("  PASSWORD RESET CODE (console mode - no SMTP_HOST set in .env)")
    print(line)
    print(f"  To      : {to_address}")
    print(f"  Learner : {first_name}")
    print(f"  CODE    : {code}")
    print(f"  Expires : in {OTP_MINUTES} minutes")
    print(line)
    print("  Type this code on the reset page. To send real email instead,")
    print("  fill in the SMTP_ settings in .env - see config.py.")
    print(line + "\n")


def send_reset_code(to_address: str, first_name: str, code: str) -> bool:
    """Deliver a reset code. Returns whether it was actually sent.

    Never raises. See the note in the module docstring on why a mail failure
    must stay invisible to the caller.
    """
    if not is_configured():
        _print_to_console(to_address, first_name, code)
        return True

    message = EmailMessage()
    message["Subject"] = "Your UNIZULU Chatbot password reset code"
    message["From"] = SMTP_FROM
    message["To"] = to_address

    # Plain text first, HTML second. A mail client shows the last part it can
    # render, so this order gives HTML where possible and readable text
    # everywhere else.
    message.set_content(_plain_text(first_name, code))
    message.add_alternative(_html(first_name, code), subtype="html")

    try:
        # A timeout matters: without one, an unreachable mail server leaves
        # the learner's request hanging until the browser gives up.
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            # STARTTLS upgrades the connection to encrypted. Without it the
            # password below - and the code - travel in the clear.
            server.starttls()

            if SMTP_USER:
                server.login(SMTP_USER, SMTP_PASSWORD)

            server.send_message(message)

        print(f"[email] reset code sent to {to_address}")
        return True

    except smtplib.SMTPAuthenticationError:
        print(
            "[email] LOGIN REJECTED. With Gmail this almost always means a "
            "normal account password was used instead of an App Password. "
            "Turn on 2-Step Verification, then create an App Password and put "
            "that in SMTP_PASSWORD."
        )
    except smtplib.SMTPException as error:
        print(f"[email] the mail server refused the message: {error}")
    except OSError as error:
        # Wrong host, wrong port, no network, firewall.
        print(f"[email] could not reach {SMTP_HOST}:{SMTP_PORT} - {error}")

    # Falling back to the console means a broken mail setup does not stop the
    # feature from being demonstrated.
    print("[email] falling back to printing the code in this terminal")
    _print_to_console(to_address, first_name, code)

    return False


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    print(f"mode: {describe_mode()}\n")

    sent = send_reset_code("learner@example.com", "Sfundo", "483921")

    print(f"send_reset_code returned {sent}")

    if not is_configured():
        print(
            "\nTo try real email, add the SMTP_ settings to .env and run this "
            "again. With Gmail you need an App Password, not your normal one."
        )
