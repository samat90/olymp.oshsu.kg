// Keep jQuery global: select2, the markdown editor and Semantic UI in admin widgets use window.jQuery.
// Django's own copy of this file calls jQuery.noConflict(true), which would remove it.
var django = django || {};
django.jQuery = jQuery;
