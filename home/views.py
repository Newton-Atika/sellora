from django.shortcuts import render


def index(request):
    return render(request, "home/index.html")


def privacy_policy(request):
    return render(request, "home/privacy_policy.html")


def terms_of_use(request):
    return render(request, "home/terms_of_use.html")

def demo(request):
    return render(request, "home/demo.html")

def sitemap(request):
    return render(
        request,
        "home/sitemap.xml",
        {
            "domain": "https://uzaora.com"
        },
        content_type="application/xml"
    )
