/**
 * Language script validator for frontend prompt input.
 *
 * Enforces that prompt input must be either English (Latin script) or Kannada script.
 * Rejects other scripts (Devanagari/Hindi, Tamil, Telugu, Malayalam, Bengali, Arabic, Cyrillic, CJK, etc.)
 * with a friendly message before network dispatch.
 */

// Matches non-Latin and non-Kannada alphabet scripts:
// - \u0900-\u0C7F: Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu (skips Kannada \u0C80-\u0CFF)
// - \u0D00-\u0D7F: Malayalam
// - \u0400-\u04FF: Cyrillic
// - \u0600-\u06FF: Arabic
// - \u0370-\u03FF: Greek
// - \u4E00-\u9FFF \u3040-\u309F \u30A0-\u30FF \uAC00-\uD7AF: CJK / Japanese / Korean
const UNSUPPORTED_SCRIPT_REGEX = /[\u0900-\u0C7F\u0D00-\u0D7F\u0400-\u04FF\u0600-\u06FF\u0370-\u03FF\u4E00-\u9FFF\u3040-\u309F\u30A0-\u30FF\uAC00-\uD7AF]/

export function validatePromptLanguage(text, lang = 'en') {
  if (!text || typeof text !== 'string') {
    return { isValid: true }
  }

  if (UNSUPPORTED_SCRIPT_REGEX.test(text)) {
    const isKn = lang === 'kn'
    const errorMessage = isKn
      ? 'ಕ್ಷಮಿಸಿ, ನಾನು ಕನ್ನಡ ಅಥವಾ ಇಂಗ್ಲಿಷ್ ಅನ್ನು ಮಾತ್ರ ಅರ್ಥಮಾಡಿಕೊಳ್ಳಬಲ್ಲೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ಕನ್ನಡ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಟೈಪ್ ಮಾಡಿ.'
      : 'Sorry, I can only understand Kannada or English. Please type your prompt in Kannada or English.'
    return {
      isValid: false,
      errorMessage,
    }
  }

  return { isValid: true }
}
