"""Shared checkout markup; no payment or order side effects."""
from html import escape


def consent_valid(data):
    return all(data.get(key) == '1' for key in ('terms', 'privacy', 'ai_policy'))


def render(email, lang, form, button, enabled=True, checking=False, error='', amount='13.00'):
    from decimal import Decimal
    amount = format(Decimal(amount), '.2f')
    price_label = amount[:-3] if amount.endswith('.00') else amount
    def t(en, zh):
        return zh if lang == 'zh' else en
    rows = []
    for key, path, en, zh, en_copy, zh_copy in (
        ('terms','terms','Terms of Service','服务条款','I agree to the {link}, including the delivery, revision and refund rules.','我同意{link}，包括交付、修改和退款规则。'),
        ('privacy','privacy','Privacy Policy','隐私政策','I have read the {link} and understand how my information is used.','我已阅读{link}，了解个人信息的使用方式。'),
        ('ai_policy','ai-policy','AI Use Policy','AI 使用政策','I agree to the {link} and understand that my questionnaire information is used with AI to personalise the gift.','我同意{link}，并知晓问卷信息将用于 AI 辅助个性化礼物制作。'),
    ):
        link = f'<a href="/{path}/?lang={lang}" target="_blank" rel="noopener">{t(en,zh)}</a>'
        rows.append(f'<label class="checkout-consent" for="agree-{key}"><input id="agree-{key}" type="checkbox" name="{key}" value="1" aria-required="true"><span>{t(en_copy,zh_copy).format(link=link)}</span></label>')
    notice = t('TEST MODE · Test cards only. No real charge, production or delivery.','测试模式 · 仅使用测试卡，不真实扣款、不触发正式制作或交付。') if enabled else t('Card payments are currently unavailable. You can use a valid full-discount code.','银行卡付款暂不可用，可使用有效全免券。')
    if checking:
        notice = t('Confirmation is pending. Retry with the same discount code; do not pay again.','核销结果待确认。请使用原优惠码重试，请勿重复付款。')
    pay = button('pay',t('Test payment · £'+price_label+' →','测试付款 · £'+price_label+' →')) if enabled and not checking else ''
    coupon = '<section class="checkout-coupon" aria-labelledby="promo-label"><div class="coupon-fields"><label id="promo-label" for="promo">'+t('Full-discount code','全免优惠码')+'</label><input id="promo" name="promo" maxlength="40" autocomplete="off">'+button('redeem',t('Apply code & place order · £0','使用全免券并下单 · £0'),True)+'</div></section>'
    consent = '<fieldset class="checkout-agreements"><legend>'+t('Before you pay','付款前请确认')+'</legend>'+''.join(rows)+'</fieldset>'
    content = '<p class="error" role="alert">'+escape(error)+'</p>'+consent+pay+coupon
    later = '' if checking else '<div class="checkout-later">'+form(button('skip',t('Save order & pay later','保存订单，稍后付款'),True))+'<p>'+t('Your answers are saved. Production starts only after confirmed payment.','问卷已保存，确认付款后才会开始制作。')+'</p></div>'
    return '<link rel="stylesheet" href="/questionnaire/style.css?v=checkout13"><div class="checkout-card"><div class="price"><div><b>Shared Memory</b><span>'+t('One personalised digital gift','一份个性化电子礼物')+'</span></div><b>£'+amount+'</b></div><div class="checkout-email"><span>'+t('Delivery email','交付邮箱')+'</span><b>'+escape(email)+'</b></div><p class="checkout-test" role="note">'+notice+'</p>'+form(content)+later+'</div>'
