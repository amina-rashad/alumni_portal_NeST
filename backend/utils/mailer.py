import smtplib
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import current_app


def _wrap_responsive_html_email(subject: str, body: str) -> tuple[str, str]:
    """Wrap broadcast content in a responsive HTML email template with plain-text fallback."""
    has_html = bool(re.search(r"<[a-z][\s\S]*>", body or "", re.IGNORECASE))
    formatted_html = (
        body
        if has_html
        else "".join(
            f"<p style='margin: 0 0 12px 0; line-height: 1.6;'>{p.replace(chr(10), '<br/>')}</p>"
            for p in (body or "").split("\n\n")
            if p.strip()
        )
        or f"<p style='margin: 0; line-height: 1.6;'>{(body or '').replace(chr(10), '<br/>')}</p>"
    )

    plain_text = re.sub(r"<br\s*/?>", "\n", body or "", flags=re.IGNORECASE)
    plain_text = re.sub(r"</p\s*>", "\n\n", plain_text, flags=re.IGNORECASE)
    plain_text = re.sub(r"<[^>]+>", " ", plain_text)
    plain_text = re.sub(r"[ \t]+", " ", plain_text).strip()

    html_body = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{subject}</title>
  <style>
    @media only screen and (max-width: 620px) {{
      .email-shell {{ width: 100% !important; border-radius: 12px !important; }}
      .email-pad {{ padding: 20px 16px !important; }}
    }}
    .email-body-content img, .email-body-content table {{ max-width: 100% !important; height: auto !important; }}
  </style>
</head>
<body style="margin: 0; padding: 16px; background-color: #f1f5f9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1e293b;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width: 100%; border-collapse: collapse;">
    <tr>
      <td align="center">
        <table role="presentation" class="email-shell" width="600" cellspacing="0" cellpadding="0" border="0" style="width: 100%; max-width: 600px; background: #ffffff; border-radius: 16px; overflow: hidden; border: 1px solid #e2e8f0;">
          <tr>
            <td class="email-pad" style="background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); padding: 24px 28px; border-bottom: 3px solid #c8102e;">
              <div style="color: #ffffff; font-size: 19px; font-weight: 800; margin: 0;">NeST <span style="color: #c8102e;">Digital</span> &bull; NDA Connect</div>
              <div style="color: #94a3b8; margin-top: 4px; font-size: 12px; font-weight: 600; text-transform: uppercase;">Talent Acquisition &amp; Alumni Network</div>
            </td>
          </tr>
          <tr>
            <td class="email-pad email-body-content" style="padding: 28px; font-size: 15px; line-height: 1.65; color: #334155; word-break: break-word; overflow-wrap: anywhere;">
              {formatted_html}
            </td>
          </tr>
          <tr>
            <td class="email-pad" style="background-color: #f8fafc; padding: 18px 28px; text-align: center; border-top: 1px solid #e2e8f0; font-size: 12px; color: #64748b;">
              <p style="margin: 0;">NeST Digital NDA Connect &bull; Kochi, Kerala</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return plain_text or body, html_body

def send_email(to_email, subject, body, html_body=None):
    """
    Sends an email using the configured SMTP settings from ndaconnect@nestgroup.net.
    Raises ValueError if SMTP credentials are not configured.
    """
    server = current_app.config.get("MAIL_SERVER")
    port = current_app.config.get("MAIL_PORT")
    username = current_app.config.get("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER", username)
    use_tls = current_app.config.get("MAIL_USE_TLS")

    if not username or not password:
        raise ValueError("SMTP Configuration Error: Valid credentials must be provided to send emails.")

    # Determine HTML vs plain text
    if not html_body and ("<" in body and ">" in body):
        html_body = body
        plain_body = re.sub(r'<[^>]+>', ' ', body)
        plain_body = re.sub(r'\s+', ' ', plain_body).strip()
    else:
        plain_body = body

    try:
        msg = MIMEMultipart('alternative')
        msg['From'] = f"NeST Digital <{sender}>"
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(plain_body, 'plain'))
        if html_body:
            msg.attach(MIMEText(html_body, 'html'))

        smtp = smtplib.SMTP(server, port, timeout=25)
        if use_tls:
            smtp.starttls()
        
        smtp.login(username, password)
        smtp.sendmail(username, [to_email], msg.as_string())
        smtp.quit()
        print(f"SUCCESS: Email sent to {to_email} from {sender}")
        return True
    except Exception as e:
        print(f"ERROR: Failed to send email to {to_email}: {e}")
        return False

def broadcast_email(recipients, subject, body, html_body=None):
    """
    Broadcasts real emails to multiple recipients using a single authenticated SMTP session
    from ndaconnect@nestgroup.net.
    """
    if not recipients:
        return 0

    server = current_app.config.get("MAIL_SERVER")
    port = current_app.config.get("MAIL_PORT")
    username = current_app.config.get("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER", username)
    use_tls = current_app.config.get("MAIL_USE_TLS")

    if not username or not password:
        raise ValueError("SMTP Configuration Error: Valid credentials must be provided to send emails.")

    # Wrap in responsive HTML email template unless a full HTML body was explicitly passed
    if not html_body:
        plain_body, html_body = _wrap_responsive_html_email(subject, body)
    else:
        plain_body = re.sub(r'<[^>]+>', ' ', body)
        plain_body = re.sub(r'\s+', ' ', plain_body).strip()

    success_count = 0
    try:
        smtp = smtplib.SMTP(server, port, timeout=30)
        if use_tls:
            smtp.starttls()
        
        smtp.login(username, password)
        print(f"INFO: Logged into SMTP {server} as {username} for broadcast")

        for email in recipients:
            clean_email = (email or "").strip()
            if not clean_email or "@" not in clean_email:
                continue
            try:
                msg = MIMEMultipart('alternative')
                msg['From'] = f"NeST Digital <{sender}>"
                msg['To'] = clean_email
                msg['Subject'] = subject
                msg.attach(MIMEText(plain_body, 'plain'))
                if html_body:
                    msg.attach(MIMEText(html_body, 'html'))

                smtp.sendmail(username, [clean_email], msg.as_string())
                success_count += 1
                print(f"SUCCESS: Broadcast email delivered to {clean_email}")
            except Exception as single_err:
                print(f"ERROR: Failed to deliver broadcast to {clean_email}: {single_err}")

        smtp.quit()
    except Exception as batch_err:
        print(f"CRITICAL: SMTP broadcast session failure: {batch_err}")

    return success_count
