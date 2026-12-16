import asyncio
from google import genai
from app.core.config import settings

async def main():
    client = genai.Client(api_key=settings.GEMINI_API_KEY)

    try:
        response = await client.aio.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents="Reply with exactly: Synaphex connection successful"
        )

        print("SUCCESS!")
        print(response.text)

    except Exception as e:
        print("GEMINI ERROR:")
        print(type(e).__name__)
        print(e)

    finally:
        await client.aio.aclose()


asyncio.run(main())